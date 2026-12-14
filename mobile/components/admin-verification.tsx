import { useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { Alert, AppState } from 'react-native';

import type { VerificationQueueItem } from '../services/auth-api';
import { ApiError } from '../services/api';
import { authMessage } from '../services/form-policy';
import { generateOperationKey } from '../services/secure-operation-key';
import { useSession } from '../services/session-provider';
import { displayLocalTime } from '../services/workflow-screen-policy';
import { Busy, Button, Card, Copy, Heading, Message } from './form';

export function AdminVerification({ accountId }: { accountId: string }) {
  const { api, session } = useSession();
  const [items, setItems] = useState<VerificationQueueItem[]>([]);
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [approving, setApproving] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const active = useRef(false);
  const reading = useRef(true);
  const writing = useRef(false);
  const sequence = useRef(0);
  const retry = useRef<{ id: string; version: number; key: string } | null>(null);

  const currentAdmin = useCallback(() => {
    const state = session.getSnapshot();
    return active.current && state.status === 'signed-in' && state.account.role === 'ADMIN' && state.account.id === accountId;
  }, [accountId, session]);

  const read = useCallback(async (offset = 0) => {
    if (!currentAdmin()) return;
    const version = ++sequence.current;
    reading.current = true;
    setLoading(true);
    setError('');
    try {
      const page = await session.authorized((access) => api.verificationQueue(access, offset));
      if (!currentAdmin() || version !== sequence.current) return;
      setItems((previous) => offset ? [...new Map([...previous, ...page.items].map((item) => [item.id, item])).values()] : page.items);
      setNextOffset(page.nextOffset);
    } catch (failure) {
      if (!currentAdmin() || version !== sequence.current) return;
      setItems([]);
      setNextOffset(null);
      setError(authMessage(failure));
    } finally {
      if (currentAdmin() && version === sequence.current) {
        reading.current = false;
        setLoading(false);
      }
    }
  }, [api, currentAdmin, session]);

  useFocusEffect(useCallback(() => {
    active.current = AppState.currentState !== 'background' && AppState.currentState !== 'inactive';
    void read();
    const listener = AppState.addEventListener('change', (state) => {
      active.current = state === 'active';
      if (active.current) void read();
      else sequence.current += 1;
    });
    return () => {
      active.current = false;
      sequence.current += 1;
      listener.remove();
    };
  }, [read]));

  function confirm(item: VerificationQueueItem) {
    const version = sequence.current;
    Alert.alert('Verify this organisation?', item.name, [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Approve', onPress: () => void approve(item, version) },
    ]);
  }

  async function approve(item: VerificationQueueItem, version: number) {
    if (!currentAdmin() || version !== sequence.current || reading.current || writing.current || error) return;
    writing.current = true;
    setApproving(item.id);
    setNotice('');
    try {
      if (retry.current?.id !== item.id || retry.current.version !== item.verification_version) {
        retry.current = { id: item.id, version: item.verification_version, key: generateOperationKey() };
      }
      const { key } = retry.current;
      await session.authorized((access) => {
        if (!currentAdmin() || version !== sequence.current) throw new Error('The review changed.');
        return api.approveOrganisation(access, item, key);
      });
      retry.current = null;
      if (currentAdmin()) setNotice(`${item.name} is verified.`);
    } catch (failure) {
      if (currentAdmin()) {
        setNotice(failure instanceof ApiError && failure.status === 409
          ? 'This request changed. Check the refreshed queue before approving.'
          : 'Approval could not be confirmed. Check the refreshed queue.');
      }
    } finally {
      writing.current = false;
      if (session.getSnapshot().status === 'signed-in') setApproving(null);
      if (currentAdmin()) void read();
    }
  }

  return <>
    <Heading>Verification requests</Heading>
    {notice && <Message>{notice}</Message>}
    {error && <Message tone="error">{error}</Message>}
    {loading && <Busy label="Loading verification requests." />}
    {!loading && !error && items.length === 0 && <Card><Copy>No organisations are waiting for verification.</Copy></Card>}
    {items.map((item) => <Card key={item.id}>
      <Heading>{item.name}</Heading>
      <Copy>{item.type === 'DONOR' ? 'Donor' : 'Recipient'} · {item.primary.area_label}</Copy>
      <Copy>Submitted {displayLocalTime(item.submitted_at)}</Copy>
      {item.verification_status === 'SUSPENDED' && <Copy>Suspended · location correction submitted</Copy>}
      <Button label="Approve verification" accessibilityLabel={`Approve verification for ${item.name}`}
        busy={approving === item.id} disabled={loading || approving !== null} onPress={() => confirm(item)} />
    </Card>)}
    {nextOffset !== null && <Button label="Load more requests" secondary disabled={loading || approving !== null}
      onPress={() => void read(nextOffset)} />}
    <Button label={error ? 'Retry verification queue' : 'Refresh requests'} secondary disabled={loading || approving !== null}
      onPress={() => void read()} />
  </>;
}
