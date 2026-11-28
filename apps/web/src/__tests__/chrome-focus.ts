/**
 * What Chrome does and jsdom does not: a focused node that React removes or moves is blurred
 * while still attached — `blur` and `focusout` with no `relatedTarget`, `<body>` active meanwhile —
 * synchronously inside the DOM call, so inside React's commit. jsdom's own `blur()` fires exactly
 * those events, so calling it before the DOM operation reproduces Chrome (measured in Chromium
 * 2026-11-27). React then gives the focus back to a node it only moved (it is still on the page);
 * a node it removed, or replaced by another, is gone with it.
 */

function blurIfHolding(node: Node): void {
  const active = document.activeElement;
  if (!(active instanceof HTMLElement) || active === document.body) return;
  if (node === active || node.contains(active)) active.blur();
}

/**
 * @param options.moves - Also blur a node moved within the page (a reorder), as Chrome does.
 * @returns What puts the DOM's own methods back.
 */
export function emulateChromeBlur({ moves = true }: { moves?: boolean } = {}): () => void {
  const proto = Node.prototype;
  const { removeChild, insertBefore, appendChild } = proto;
  proto.removeChild = function chromeRemoveChild<T extends Node>(this: Node, child: T): T {
    blurIfHolding(child);
    removeChild.call(this, child);
    return child;
  };
  if (moves) {
    proto.insertBefore = function chromeInsertBefore<T extends Node>(
      this: Node,
      node: T,
      child: Node | null
    ): T {
      // A node already on the page is MOVED: Chrome blurs it on the way.
      if (node.isConnected) blurIfHolding(node);
      insertBefore.call(this, node, child);
      return node;
    };
    proto.appendChild = function chromeAppendChild<T extends Node>(this: Node, node: T): T {
      if (node.isConnected) blurIfHolding(node);
      appendChild.call(this, node);
      return node;
    };
  }
  return () => {
    proto.removeChild = removeChild;
    proto.insertBefore = insertBefore;
    proto.appendChild = appendChild;
  };
}
