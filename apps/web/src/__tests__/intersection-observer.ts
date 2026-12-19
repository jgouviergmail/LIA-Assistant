/**
 * A controllable IntersectionObserver for jsdom, which ships none: a test installs it with
 * `vi.stubGlobal('IntersectionObserver', FakeIntersectionObserver)`, then tells an observer
 * what the browser would have seen (`intersect`). Every observer built is kept, so a test can
 * prove a watch was re-armed (a new instance) or let go (`disconnected`).
 */
export class FakeIntersectionObserver {
  static instances: FakeIntersectionObserver[] = [];

  observed: Element[] = [];
  disconnected = false;

  constructor(
    readonly callback: (entries: { isIntersecting: boolean; target: Element }[]) => void,
    readonly options?: IntersectionObserverInit
  ) {
    FakeIntersectionObserver.instances.push(this);
  }

  observe(element: Element): void {
    this.observed.push(element);
  }

  unobserve(element: Element): void {
    this.observed = this.observed.filter(target => target !== element);
  }

  disconnect(): void {
    this.disconnected = true;
    this.observed = [];
  }

  takeRecords(): [] {
    return [];
  }

  /** Report every watched element as entering (or leaving) the observer's root. */
  intersect(isIntersecting = true): void {
    this.callback(this.observed.map(target => ({ isIntersecting, target })));
  }

  /** The newest observer still watching something. */
  static live(): FakeIntersectionObserver | undefined {
    return FakeIntersectionObserver.instances
      .filter(observer => !observer.disconnected && observer.observed.length > 0)
      .at(-1);
  }

  static reset(): void {
    FakeIntersectionObserver.instances = [];
  }
}
