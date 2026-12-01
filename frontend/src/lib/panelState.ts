export interface PanelInput {
  loading: boolean;
  error?: string;
  isEmpty?: boolean;
}

/**
 * Which state a panel is in, for both interfaces: an error beats loading, and
 * an empty result is only "empty" once the request has actually succeeded.
 */
export function panelState({ loading, error, isEmpty }: PanelInput) {
  if (error) return 'error';
  if (loading) return 'loading';
  return isEmpty ? 'empty' : 'ready';
}
