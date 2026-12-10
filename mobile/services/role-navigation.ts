import { isActionHandled } from 'expo-router';
import type { TabNavigationState } from 'expo-router';
import type { JSTabsProps } from 'expo-router/js-tabs';

type RoleTabState = TabNavigationState<Record<string, object | undefined>>;

export function roleTabs(role: string | undefined) {
  if (role === 'DONOR') return ['donations/index', 'donations/history', 'profile'] as const;
  if (role === 'RECIPIENT') return ['browse/index', 'pickups/index', 'profile'] as const;
  return ['profile'] as const;
}

export function roleTabRouter(visible: readonly string[]): NonNullable<JSTabsProps['UNSTABLE_router']> {
  const home = visible.find((name) => name === 'donations/index' || name === 'browse/index');

  function cleanHistory(state: RoleTabState): RoleTabState {
    const active = state.routes[state.index];
    if (active && active.name === home) {
      if (state.history?.length === 1 && state.history[0]?.key === active.key) return state;
      return { ...state, history: [{ type: 'route', key: active.key }] };
    }
    const history = state.history?.filter(({ key }) => state.routes.some((route) =>
      route.key === key && visible.includes(route.name),
    ));
    return history?.length === state.history?.length ? state : { ...state, history };
  }

  return (router) => ({
    getStateForAction(state, action, options) {
      const current = cleanHistory(state);
      // Keep the navigator's deduplicated history and only supply a home destination when it runs out.
      let result = router.getStateForAction(current, action, options);
      if (!isActionHandled(result) && action.type === 'GO_BACK' &&
          (action.target == null || action.target === current.key)) {
        const fallback = home && current.routes[current.index]?.name !== home
          ? router.actionCreators?.jumpTo?.(home) : undefined;
        if (fallback) result = router.getStateForAction(current, fallback, options);
      }
      return isActionHandled(result) ? { ...result, state: cleanHistory(result.state) } : result;
    },
  });
}
