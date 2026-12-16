import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { colors } from '../constants/theme';

import { isPickupOtpRevoked } from '../services/donor-otp-memory';
import { canPresentPickupCode, validPickupCode } from '../services/reservations-api';
import type { PickupOtpStatus } from '../services/reservations-api';
import { generateOperationKey } from '../services/secure-operation-key';
import { mayHaveCommitted, supplyDemandError } from '../services/supply-demand-errors';
import { displayLocalTime } from '../services/workflow-screen-policy';
import { Button, Busy, Card, Copy, Field, Heading, Message } from './form';
import type { ScopedView } from './use-workflow';

type Observation = { status: PickupOtpStatus; estimatedServerTime: number; receivedAt: number; validCache: () => boolean };

function serverTime(observation: Observation) {
  return observation.estimatedServerTime + Math.max(0, performance.now() - observation.receivedAt);
}

export function PickupOtp({ view, id, donor, reconcile, confirmed }: {
  view: ScopedView; id: string; donor: boolean; reconcile: () => void; confirmed?: () => void;
}) {
  const { scope, ticket, supplyDemand: { reservations, donorOtp } } = view;
  const [observation, setObservation] = useState<Observation>();
  const presented = useSyncExternalStore(donorOtp.subscribe, () => donor ? donorOtp.get(scope, id) : undefined);
  const [input, setInput] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [, tick] = useState(0);
  const active = useRef(false);
  const writePending = useRef(false);
  const readVersion = useRef(0);
  const visibleIssuance = useRef<string | null>(null);

  const read = useCallback(async () => {
    const validScope = ticket();
    const validCache = donorOtp.ticket(scope);
    const version = ++readVersion.current;
    const valid = () => active.current && validScope() && version === readVersion.current;
    const check = () => { if (!valid()) throw new Error('The pickup view changed.'); };
    const started = performance.now();
    try {
      check();
      const status = await reservations.otpStatus(scope, id, check);
      if (!valid()) return undefined;
      const receivedAt = performance.now();
      const next = {
        status, receivedAt, estimatedServerTime: Date.parse(status.server_time) + receivedAt - started, validCache,
      };
      // Any stale reissue or organisation state discovered by a fresh read removes
      // the displayed value immediately.
      if (donor) donorOtp.reconcile(scope, status, serverTime(next), validCache);
      if (visibleIssuance.current !== status.issuance_id || status.state !== 'CURRENT' || status.attempt_limit_until) {
        setInput('');
      }
      visibleIssuance.current = status.issuance_id;
      setObservation(next);
      const pending = reservations.otpRecovery(scope, id);
      if (pending && pending.issuanceId !== status.issuance_id) reservations.clearOtpRecovery(scope, id, pending.key);
      return next;
    } catch (error) {
      if (valid()) {
        const safe = supplyDemandError(error);
        if (donor) {
          if (isPickupOtpRevoked(safe.code)) donorOtp.discard(scope, id);
          else if (validCache()) donorOtp.hide();
        }
        setInput('');
        setObservation(undefined);
        setNotice(safe.message);
        if (donor && safe.code === 'RESERVATION_STATE_CONFLICT') reconcile();
      }
      return undefined;
    } finally {
      if (valid()) setLoading(false);
    }
  }, [donor, donorOtp, id, reconcile, reservations, scope, ticket]);

  useEffect(() => {
    active.current = true;
    const request = setTimeout(() => void read(), 0);
    return () => { clearTimeout(request); active.current = false; readVersion.current += 1; };
  }, [read]);

  useEffect(() => {
    const timer = setInterval(() => {
      tick((value) => value + 1);
      if (!observation) return;
      const { status } = observation;
      const now = serverTime(observation);
      if (status.expires_at && now >= Date.parse(status.expires_at)) {
        setInput('');
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [observation]);

  useEffect(() => {
    if (!presented) return;
    const timer = setInterval(() => {
      if (!writePending.current) void read();
    }, 3000);
    return () => clearInterval(timer);
  }, [presented, read]);

  const now = observation ? serverTime(observation) : 0;
  const status = !donor || observation?.validCache() ? observation?.status : undefined;
  const issueLimit = status?.issue_limit_until && now < Date.parse(status.issue_limit_until);
  const attemptLimit = status?.attempt_limit_until && now < Date.parse(status.attempt_limit_until);
  const current = status?.state === 'CURRENT' && !!status.expires_at && now < Date.parse(status.expires_at);
  const visibleCode = !sending && presented && status && canPresentPickupCode(presented, status, now) ? presented : undefined;

  async function submit() {
    if (!status || writePending.current || attemptLimit || (donor && issueLimit) ||
      (!donor && (!current || !status.issuance_id || !validPickupCode(input)))) return;
    writePending.current = true;
    ++readVersion.current;
    const validScope = ticket();
    const validCache = donorOtp.ticket(scope);
    const here = () => active.current && validScope();
    const check = () => { if (!here()) throw new Error('The pickup view changed.'); };
    let dispatched = false;
    let operationKey: string | undefined;
    setSending(true);
    setNotice('');
    setInput('');
    try {
      check();
      if (donor) {
        const key = generateOperationKey();
        const receipt = await reservations.issueOtp(scope, id, status.issuance_id, key, () => {
          check();
          dispatched = true;
        });
        if (!here()) return;
        const confirmed = await read();
        if (here() && validCache() && confirmed && canPresentPickupCode(receipt, confirmed.status, serverTime(confirmed))) {
          donorOtp.remember(scope, confirmed.status, receipt, serverTime(confirmed), validCache);
        } else if (here() && confirmed) {
          setNotice('The code is unavailable. Check the current pickup before reissuing.');
        }
      } else if (status.issuance_id) {
        const existing = reservations.otpRecovery(scope, id);
        const issuanceId = status.issuance_id;
        const key = existing?.issuanceId === issuanceId ? existing.key : generateOperationKey();
        operationKey = key;
        await reservations.verifyOtp(scope, id, issuanceId, input, key, () => {
          check();
          reservations.rememberOtpVerification(scope, id, { issuanceId, key });
          dispatched = true;
        });
        reservations.clearOtpRecovery(scope, id, key);
        if (here()) { confirmed?.(); reconcile(); }
      }
    } catch (error) {
      const safe = supplyDemandError(error);
      const uncertain = dispatched && mayHaveCommitted(error) && safe.code !== 'IDEMPOTENCY_CONFLICT';
      if (!uncertain && operationKey) reservations.clearOtpRecovery(scope, id, operationKey);
      if (!here()) return;
      if (!dispatched && safe.code === 'unknown') {
        setNotice('Secure operation keys are unavailable on this device.');
      } else {
        setNotice(uncertain
          ? (donor ? 'Code delivery is uncertain. Check the pickup before choosing to reissue.' : 'Pickup confirmation is uncertain. Checking the pickup.')
          : safe.message);
      }
      if ((uncertain && !donor) || safe.action === 'refresh-access' || safe.code === 'RESERVATION_STATE_CONFLICT') {
        reconcile();
      } else if (dispatched) {
        await read();
      }
    } finally {
      writePending.current = false;
      if (here()) setSending(false);
    }
  }

  const pending = !!status && reservations.otpRecovery(scope, id)?.issuanceId === status.issuance_id;
  return <Card>
    <Heading>{donor ? 'Handover code' : 'Confirm pickup'}</Heading>
    {loading && <Busy label="Checking handover status" />}
    {notice ? <Message>{notice}</Message> : null}
    {attemptLimit && status?.attempt_limit_until && <Message>
      Too many incorrect codes. Try again after {displayLocalTime(status.attempt_limit_until)}.
    </Message>}
    {donor && issueLimit && status?.issue_limit_until && <Message>
      Another code can be issued after {displayLocalTime(status.issue_limit_until)}.
    </Message>}
    {visibleCode?.code && <>
      <View accessible accessibilityLabel={visibleCode.code.split('').join(' ')} style={styles.digits}>
        {visibleCode.code.split('').map((digit, index) => <Text accessible={false} key={index} style={styles.digit}>{digit}</Text>)}
      </View>
      <Copy>Valid until {displayLocalTime(visibleCode.expires_at)}.</Copy>
    </>}
    {donor && status?.expires_at && !visibleCode && current && !attemptLimit && !sending && <Copy>
      A code is active until {displayLocalTime(status.expires_at)}. Its digits are unavailable on this device. Reissue if needed.
    </Copy>}
    {!donor && status && !current && <Copy>
      {status.state === 'NOT_ISSUED' ? 'Ask the donor to generate a code.' : 'Ask the donor for a new code.'}
    </Copy>}
    {!donor && status && current && !attemptLimit && <>
      {pending && <Copy>Confirmation was interrupted. Re-enter the same code to retry safely.</Copy>}
      <Field label="Six-digit pickup code" value={input}
        onChangeText={(value) => setInput(value.replace(/[^0-9]/g, '').slice(0, 6))}
        keyboardType="number-pad" maxLength={6} autoComplete="off" importantForAutofill="no"
        autoCorrect={false} editable={!sending} />
    </>}
    {status && <Button label={donor ? (status.issuance_id ? 'Reissue code' : 'Generate code') : 'Confirm pickup'}
      onPress={() => void submit()} busy={sending}
      disabled={sending || !!attemptLimit || (donor ? !!issueLimit : !current || !validPickupCode(input))} />}
    <Button label="Refresh handover status" secondary disabled={sending} onPress={() => {
      setNotice('');
      setInput('');
      setObservation(undefined);
      void read();
    }} />
  </Card>;
}

const styles = StyleSheet.create({
  digits: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  digit: { flexGrow: 1, minWidth: 32, textAlign: 'center', paddingVertical: 8, color: colors.primaryDark,
    borderRadius: 10, backgroundColor: colors.soft, fontSize: 24, fontWeight: '700', fontVariant: ['tabular-nums'] },
});
