import { Component, type ErrorInfo, type ReactNode } from "react";
import { captureFrontendException } from "../observability";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

export default class ErrorBoundary extends Component<
  ErrorBoundaryProps,
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    captureFrontendException(error, info.componentStack ?? undefined);
  }

  render(): ReactNode {
    if (this.state.hasError) {
      return (
        <main className="error-boundary" role="alert">
          <h1>页面遇到了一点问题</h1>
          <p>错误已记录。请刷新页面重试。</p>
          <button
            type="button"
            className="primary-button"
            onClick={() => window.location.reload()}
          >
            刷新页面
          </button>
        </main>
      );
    }
    return this.props.children;
  }
}