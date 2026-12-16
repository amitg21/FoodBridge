import { Busy, Button, Card, Heading, Message, Screen } from '../../components/form';
import { PrimaryLocation } from '../../components/primary-location';
import { useSavedPrimaryLocation, useWorkflowAccess } from '../../components/use-workflow';
import type { ScopedView } from '../../components/use-workflow';
import type { Membership } from '../../services/auth-api';

function PrimaryLocationPanel({ view, membership }: { view: ScopedView; membership: Membership }) {
  const detail = useSavedPrimaryLocation(view);
  const ready = view.lookup.fresh && !detail.readOnly;
  const error = view.lookup.error || detail.error?.message;
  return <Card>
    <PrimaryLocation membership={membership} saved={ready ? detail.data : undefined} disabled={!ready}
      refreshed={async () => { await view.refresh(); }} />
    {error ? <>
      <Message tone="error">{error}</Message>
      <Button label="Try again" secondary onPress={() => void view.refresh()} />
    </> : !ready && <Busy label="Loading location" />}
  </Card>;
}

export default function PrimaryLocationScreen() {
  const view = useWorkflowAccess();
  const membership = view.scope && view.supplyDemand.scope.membership().value;
  return <Screen underHeader>
    {membership && view.scope
      ? <PrimaryLocationPanel key={view.scope.epoch} view={{ ...view, scope: view.scope }} membership={membership} />
      : <>
        <Heading>Location</Heading>
        {view.lookup.error ? <>
          <Message tone="error">{view.lookup.error}</Message>
          <Button label="Try again" secondary onPress={() => void view.refresh()} />
        </> : !view.lookup.checked ? <Busy label="Loading location" /> :
          <Message>Set up your organisation before choosing a location.</Message>}
      </>}
  </Screen>;
}
