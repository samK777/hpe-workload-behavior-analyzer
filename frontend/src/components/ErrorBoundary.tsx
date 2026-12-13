import { Component, type ReactNode } from 'react';
import { Callout } from './ui';

/** A page that breaks says so and can be opened again. The menu and the other pages keep working. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  componentDidCatch(error: unknown) {
    console.error(error);
  }

  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <div style={{ padding: 16 }}>
        <Callout tone="warn" title="This page could not be shown.">
          The program may have been updated or restarted. Load it again. If it still does not open, check that the window where you started the program is open.
          <div style={{ marginTop: 8 }}>
            <button className="btn sm" onClick={() => location.reload()}>
              Load again
            </button>
          </div>
        </Callout>
      </div>
    );
  }
}
