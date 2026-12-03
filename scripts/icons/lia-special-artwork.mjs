/**
 * Authored LIA color zones for objects and stateful shapes on Lucide ISC geometry,
 * and the objects LIA draws outright where no collection has them.
 */
function splitContour(entry, { node, paint, clip }) {
  return (
    node(entry, {
      fill: 'none',
      stroke: paint.primary,
      'stroke-width': 1.8,
      'clip-path': clip('<rect x="0" y="0" width="12" height="24"/>', 'left'),
    }) +
    node(entry, {
      fill: 'none',
      stroke: paint.secondary,
      'stroke-width': 1.8,
      'clip-path': clip('<rect x="12" y="0" width="12" height="24"/>', 'right'),
    })
  );
}

function stateShape(context) {
  return (
    context.draw(0, { fill: 'inherit', stroke: 'none' }) +
    splitContour(context.data.node[0], context)
  );
}

function halfStar(context) {
  const { draw, geometry } = context;
  return (
    draw(0, { fill: 'inherit', stroke: 'none' }) +
    '<path d="M12 2v16.338" fill="none" stroke="#965BC2" stroke-width="1.25"/>' +
    splitContour(geometry.Star.node[0], context)
  );
}

function pin(context) {
  const { draw, paint, data } = context;
  return (
    draw(0, { fill: 'none', stroke: paint.secondary }) +
    draw(1, { fill: 'inherit', stroke: 'none' }) +
    splitContour(data.node[1], context)
  );
}

function recordingDisc({ draw, gradient }) {
  // The recording dot is red by convention, at rest as well as live. The ring
  // stays the caller's: recording, it takes the destructive color and the pulse.
  return (
    draw(0, { fill: 'none', stroke: 'currentColor', 'stroke-width': 1.8 }) +
    `<circle cx="12" cy="12" r="6.5" fill="${gradient('record', '#FF7B72', '#E5383B')}" stroke="none"/>` +
    '<path d="M8.6 10.9a3.6 3.6 0 0 1 2.6-2.4" fill="none" stroke="#FFD3A8" stroke-width="1.3"/>'
  );
}

function circleDot({ draw, paint }) {
  return (
    draw(1, { fill: paint.surface, stroke: 'currentColor' }) +
    draw(0, { fill: paint.primary, stroke: paint.primary, 'stroke-width': 2.1 })
  );
}

function copy({ draw, gradient }) {
  return (
    `<rect x="2" y="2" width="14" height="14" rx="2" fill="${gradient('rear', '#D9B4FF', '#8854BA')}" stroke="#8854BA"/>` +
    draw(0, { fill: gradient('front', '#C8EEFF', '#55A8EB'), stroke: '#2875B5' })
  );
}

function bookmark({ data, node, clip, gradient, draw }) {
  const boundary = node(data.node[0]);
  return (
    `<rect x="4" y="2" width="16" height="5.5" fill="${gradient('band', '#DDB7FF', '#8854BA')}" clip-path="${clip(boundary)}"/>` +
    draw(0, { fill: 'none', stroke: '#2875B5', 'stroke-width': 1.8 })
  );
}

function bookmarkCheck({ draw }) {
  return (
    draw(0, { fill: '#D7C7EE', stroke: '#2875B5', 'stroke-width': 1.8 }) +
    draw(1, { fill: 'none', stroke: '#278568', 'stroke-width': 2.2 })
  );
}

function thumb({ name, data, node, clip, gradient, draw }) {
  const clipping = clip(node(data.node[0]));
  const down = name === 'ThumbsDown';
  return (
    draw(0, { fill: gradient('skin', '#FFDFAB', '#EAAF6C'), stroke: '#B27539' }) +
    `<rect x="${down ? 17 : 0}" y="${down ? 0 : 10}" width="7" height="24" fill="${gradient('cuff', '#A6BBFF', '#6179CE')}" clip-path="${clipping}"/>` +
    draw(0, { fill: 'none', stroke: '#B27539' }) +
    draw(1, { fill: 'none', stroke: '#425CA9' }) +
    `<circle cx="${down ? 19.7 : 4.3}" cy="${down ? 5.2 : 18.8}" r=".65" fill="#EEF3FF" stroke="none"/>`
  );
}

function radio({ data, node }) {
  return data.node
    .map((entry, index) =>
      node(
        entry,
        index === 4
          ? { fill: '#F8C86A', stroke: '#D28A2C', 'stroke-width': 1.2 }
          : {
              fill: 'none',
              stroke: index === 0 || index === 3 ? '#8854BA' : '#2875B5',
              'stroke-width': 2.3,
            }
      )
    )
    .join('');
}

function moon({ data, node, clip, gradient, draw }) {
  const clipping = clip(node(data.node[0]));
  return (
    draw(0, {
      fill: gradient('moon', '#FFE69E', '#F8C86A'),
      stroke: '#2875B5',
      'stroke-width': 1.3,
    }) +
    `<path d="M3 12a9 9 0 0 0 18 0" fill="none" stroke="#D28A2C" stroke-width="3.3" clip-path="${clipping}"/>` +
    draw(0, { fill: 'none', stroke: '#2875B5', 'stroke-width': 1.2 })
  );
}

function foldedMap({ data, node, clip, gradient, draw }) {
  const clipping = clip(node(data.node[0]));
  return (
    `<g clip-path="${clipping}"><rect x="0" y="0" width="9" height="24" fill="${gradient('west', '#9CE9CD', '#58B59D')}"/><rect x="9" y="0" width="6" height="24" fill="${gradient('middle', '#B7DFFF', '#55A8EB')}"/><rect x="15" y="0" width="9" height="24" fill="${gradient('east', '#D9BAF2', '#AB82C7')}"/></g>` +
    draw(0, { fill: 'none', stroke: '#426C85', 'stroke-width': 1.1 }) +
    draw(1, { fill: 'none', stroke: '#5F82A8', 'stroke-width': 1.1 }) +
    draw(2, { fill: 'none', stroke: '#5F82A8', 'stroke-width': 1.1 })
  );
}

function clipboardList({ draw, gradient }) {
  return (
    draw(1, { fill: '#E5F2FF', stroke: '#2875B5' }) +
    draw(0, { fill: gradient('clip', '#FFE199', '#F8C86A'), stroke: '#D28A2C' }) +
    draw(2, { fill: 'none', stroke: '#2875B5', 'stroke-width': 1.8 }) +
    draw(3, { fill: 'none', stroke: '#2875B5', 'stroke-width': 1.8 }) +
    draw(4, { fill: 'none', stroke: '#8854BA', 'stroke-width': 2.5 }) +
    draw(5, { fill: 'none', stroke: '#8854BA', 'stroke-width': 2.5 })
  );
}

/** A warm sun behind a blue cloud, retaining every source contour. */
function cloudSun({ draw, gradient }) {
  return (
    [0, 1, 2, 3].map(index => draw(index, { fill: 'none', stroke: '#CF8B1C' })).join('') +
    `<circle cx="12" cy="12" r="4" fill="${gradient('sun', '#FFE49A', '#F8C146')}" stroke="none"/>` +
    draw(4, { fill: 'none', stroke: '#CF8B1C' }) +
    draw(5, { fill: gradient('cloud', '#CEEFFF', '#79B9E6'), stroke: '#286A9C' })
  );
}

/** A filled green leaf and an ochre stem stay legible at navigation sizes. */
function leaf({ draw, gradient }) {
  return (
    draw(0, { fill: gradient('leaf', '#C0EDA2', '#4CA67A'), stroke: '#247657' }) +
    draw(1, { fill: 'none', stroke: '#A9681E' })
  );
}

/** Two filled hemispheres sit behind the brain's original contours and folds. */
function brain(context) {
  const { data, gradient } = context;
  const hemisphere =
    'M12 5a3 3 0 1 0-5.997.125a4 4 0 0 0-2.526 5.77A4 4 0 0 0 4.033 17.483 4 4 0 1 0 12 18Z';
  const contours = { ...context, paint: { primary: '#8C3D62', secondary: '#5B4790' } };
  return (
    `<path d="${hemisphere}" fill="${gradient('brain-left', '#FFE0EB', '#F0ACC5')}" stroke="none"/>` +
    `<path d="${hemisphere}" transform="translate(24 0) scale(-1 1)" fill="${gradient('brain-right', '#E5DBFF', '#C0ACEB')}" stroke="none"/>` +
    data.node.map(entry => splitContour(entry, contours)).join('')
  );
}

/** Violet weights on a blue bar: filled, so that training reads at navigation sizes. */
function dumbbell({ draw, gradient }) {
  const weight = { fill: gradient('weight', '#E3C8FF', '#A06AD6'), stroke: '#6E43A6' };
  return (
    draw(4, { fill: 'none', stroke: '#2875B5', 'stroke-width': 2.4 }) +
    draw(1, { fill: 'none', stroke: '#2875B5' }) +
    draw(2, { fill: 'none', stroke: '#2875B5' }) +
    draw(0, weight) +
    draw(3, weight)
  );
}

/**
 * A blue notebook with violet rings, written with an amber pen. The cover is closed
 * under the pen: a filled object has no gap for a line to pass through.
 */
function notebookPen({ draw, gradient }) {
  return (
    `<rect x="4" y="2" width="16" height="20" rx="2" fill="${gradient('cover', '#C8EEFF', '#55A8EB')}" stroke="#2875B5"/>` +
    [1, 2, 3, 4].map(index => draw(index, { fill: 'none', stroke: '#8854BA' })).join('') +
    draw(5, { fill: gradient('pen', '#FFE199', '#F8C86A'), stroke: '#D28A2C' })
  );
}

/**
 * An amber cassette with violet reels over a pale label: the meeting recorder at
 * rest. Recording, the control shows the recording dot instead (Disc).
 */
function cassetteTape({ draw, gradient }) {
  const reel = { fill: gradient('reel', '#D9B4FF', '#8854BA'), stroke: '#6E43A6' };
  return (
    draw(0, { fill: gradient('shell', '#FFE199', '#F8C86A'), stroke: '#D28A2C' }) +
    '<rect x="5" y="7" width="14" height="6.2" rx="1.5" fill="#F9F6FC" stroke="none"/>' +
    draw(2, { fill: 'none', stroke: '#6E43A6' }) +
    draw(1, reel) +
    draw(3, reel) +
    draw(4, { fill: gradient('guard', '#C8EEFF', '#55A8EB'), stroke: '#2875B5' })
  );
}

/** A violet head that speaks: its voice leaves in a blue wave, then an amber one. */
function speech({ draw, gradient }) {
  return (
    draw(0, { fill: gradient('head', '#E3C8FF', '#A06AD6'), stroke: '#6E43A6' }) +
    draw(2, { fill: 'none', stroke: '#2875B5', 'stroke-width': 2.2 }) +
    draw(1, { fill: 'none', stroke: '#D28A2C', 'stroke-width': 2.2 })
  );
}

const OBJECT_RENDERERS = {
  Brain: brain,
  CassetteTape: cassetteTape,
  Dumbbell: dumbbell,
  NotebookPen: notebookPen,
  Speech: speech,
  CloudSun: cloudSun,
  Leaf: leaf,
  Star: stateShape,
  Heart: stateShape,
  Circle: stateShape,
  Square: stateShape,
  StarHalf: halfStar,
  Pin: pin,
  Disc: recordingDisc,
  Copy: copy,
  Bookmark: bookmark,
  BookmarkCheck: bookmarkCheck,
  ThumbsUp: thumb,
  ThumbsDown: thumb,
  Radio: radio,
  Moon: moon,
  Map: foldedMap,
  ClipboardList: clipboardList,
  CircleDot: circleDot,
};

export function renderSpecialArtwork(name, context) {
  const renderer = OBJECT_RENDERERS[name];
  if (!renderer) return null;
  const { data, node, paint, gradient } = context;
  return renderer({
    ...context,
    name,
    draw: (index, extra) => node(data.node[index], extra),
    outline: () => gradient('outline', paint.primary, paint.secondary),
  });
}

/** A portable set: aerial, cabinet, loudspeaker, tuning knob and dial. */
function radioSet({ gradient }) {
  return (
    '<path d="M8 8.5 16.5 2.8" fill="none" stroke="#2875B5" stroke-width="1.7"/>' +
    '<circle cx="17" cy="2.6" r="1.3" fill="#F8C86A" stroke="#D28A2C" stroke-width="1"/>' +
    `<rect x="2.5" y="8" width="19" height="13" rx="3" fill="${gradient('cabinet', '#C8EEFF', '#55A8EB')}" stroke="#2875B5" stroke-width="1.5"/>` +
    `<circle cx="8.4" cy="14.5" r="3.7" fill="${gradient('speaker', '#D9B4FF', '#8854BA')}" stroke="#8854BA" stroke-width="1.2"/>` +
    '<circle cx="8.4" cy="14.5" r="1.2" fill="#F9F6FC" stroke="none"/>' +
    '<circle cx="16.6" cy="12.3" r="1.7" fill="#F8C86A" stroke="#D28A2C" stroke-width="1"/>' +
    '<path d="M14.2 17.2h4.8" fill="none" stroke="#F9F6FC" stroke-width="1.6"/>'
  );
}

// Drawn outright: no Lucide geometry is painted here, and none is claimed.
const CONCEPT_RENDERERS = {
  RadioSet: radioSet,
};

export function renderConceptArtwork(name, context) {
  return Object.hasOwn(CONCEPT_RENDERERS, name) ? CONCEPT_RENDERERS[name](context) : null;
}
