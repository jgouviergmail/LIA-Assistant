/** A diagnostic fault is local and never exposes the failing payload. */
import { Component, type ErrorInfo, type ReactNode } from 'react';
import { logger } from '@/lib/logger';
import { FallbackUI } from './FallbackUI';

export interface DebugPanelErrorBoundaryProps {
  children: ReactNode;
  onError?: (error: Error, errorInfo: ErrorInfo) => void;
  fallback?: ReactNode;
}

export class DebugPanelErrorBoundary extends Component<
  DebugPanelErrorBoundaryProps,
  { hasError: boolean }
> {
  state = { hasError: false };
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    // Exception strings and component props can contain the observed person's data.
    logger.error('debug_panel_render_failed');
    try {
      this.props.onError?.(error, errorInfo);
    } catch {
      logger.error('debug_panel_error_callback_failed');
    }
  }
  private retry = () => this.setState({ hasError: false });
  render() {
    if (this.state.hasError) return this.props.fallback ?? <FallbackUI onRetry={this.retry} />;
    return this.props.children;
  }
}
