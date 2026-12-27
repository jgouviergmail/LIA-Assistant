/** One owner for page/viewport suspension; invisible previews consume no frames. */

import { isInView } from '@/lib/in-view';

export function observeRigVisibility(element: HTMLElement, changed: (visible: boolean) => void) {
  let intersecting = true;
  const notify = () => changed(intersecting && !document.hidden);
  const observer =
    typeof IntersectionObserver === 'undefined'
      ? null
      : new IntersectionObserver(entries => {
          intersecting = isInView(entries);
          notify();
        });
  observer?.observe(element);
  document.addEventListener('visibilitychange', notify);
  return () => {
    observer?.disconnect();
    document.removeEventListener('visibilitychange', notify);
  };
}
