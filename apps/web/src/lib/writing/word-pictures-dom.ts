import type { NativeParagraph, NativeWordPresentation } from '@/types/writing';

type Picture = NonNullable<NativeParagraph['pictures']>[number];

function pictureElement(
  doc: Document,
  picture: Picture,
  labels: NonNullable<NativeWordPresentation['pictureLabels']>
) {
  const available = !!picture.data_url?.match(/^data:image\/(png|jpeg|gif|webp);base64,/);
  const fallback = available ? labels.image : labels.unavailable;
  const element = doc.createElement(available ? 'img' : 'span');
  element.contentEditable = 'false';
  element.setAttribute('aria-label', picture.alt || fallback);
  if (element instanceof HTMLImageElement && picture.data_url) {
    element.src = picture.data_url;
    element.alt = picture.alt || fallback;
    element.draggable = false;
    Object.assign(element.style, {
      display: 'inline-block',
      maxWidth: '100%',
      height: 'auto',
      verticalAlign: 'middle',
      width: picture.width_pt ? `${picture.width_pt}pt` : undefined,
      aspectRatio:
        picture.width_pt && picture.height_pt
          ? `${picture.width_pt}/${picture.height_pt}`
          : undefined,
    });
  } else {
    element.setAttribute('role', 'img');
    element.className =
      'inline-block size-10 rounded-lg border border-dashed bg-muted before:content-["🖼"]';
  }
  return element;
}

function insertAtOffset(field: HTMLElement, element: HTMLElement, offset: number) {
  const walker = field.ownerDocument.createTreeWalker(field, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const size = node.textContent?.length ?? 0;
    if (offset <= size) {
      const range = field.ownerDocument.createRange();
      range.setStart(node, offset);
      range.collapse(true);
      range.insertNode(element);
      return;
    }
    offset -= size;
  }
  field.append(element);
}

/** Images carry no source characters, so selections retain their exact UTF-16 coordinates. */
export function paintWordPictures(
  field: HTMLElement,
  native: NativeParagraph | undefined,
  labels: NonNullable<NativeWordPresentation['pictureLabels']>
) {
  for (const picture of [...(native?.pictures ?? [])].reverse()) {
    insertAtOffset(field, pictureElement(field.ownerDocument, picture, labels), picture.offset);
  }
}
