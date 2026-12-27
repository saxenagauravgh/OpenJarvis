/** The page a Word file is made from. The server turns its HTML into the file. */

/** The width of the text on paper, in the pixels of the screen. */
const PAPER_WIDTH = 600;
/** Pictures are sent larger than they are shown, so that they print sharp. */
const SHARPER = 3;
const PIXELS_PER_POINT = 96 / 72;

/** The size to show a picture at: never wider than the paper. */
export function sizeOnPaper(width: number, height: number, fill = false) {
  const wide = width || PAPER_WIDTH;
  const shown = Math.round(fill ? PAPER_WIDTH * 0.8 : Math.min(wide, PAPER_WIDTH));
  return { width: shown, height: Math.max(1, Math.round((shown * (height || wide / 2)) / wide)) };
}

async function asPng(image: HTMLImageElement, width: number, height: number): Promise<string> {
  const canvas = document.createElement('canvas');
  canvas.width = width * SHARPER;
  canvas.height = height * SHARPER;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('No canvas');
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL('image/png');
}

/** A graph as a picture that stands on its own. */
function graphAsImage(graph: SVGSVGElement): HTMLImageElement {
  const copy = graph.cloneNode(true) as SVGSVGElement;
  const [, , width, height] = (graph.getAttribute('viewBox') ?? '').split(/\s+/).map(Number);
  copy.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  if (width && height) {
    copy.setAttribute('width', String(width));
    copy.setAttribute('height', String(height));
  }
  copy.setAttribute('font-family', 'Helvetica, Arial, sans-serif');
  const image = document.createElement('img');
  image.alt = graph.getAttribute('aria-label') ?? '';
  const source = new XMLSerializer().serializeToString(copy);
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(source)}`;
  return image;
}

/** *root*, which is changed, as HTML without what only a screen can show. */
export async function wordPage(root: HTMLElement): Promise<string> {
  // The formulas are read from the MathML beside this.
  root.querySelectorAll('.katex-html, [data-no-print]').forEach((part) => part.remove());
  root.querySelectorAll('svg').forEach((graph) => {
    if (!graph.parentElement?.closest('svg')) graph.replaceWith(graphAsImage(graph));
  });
  for (const image of root.querySelectorAll('img')) {
    if (image.dataset.points) {
      // A piece of a page: it is sharp, and has its size on paper.
      const width = Math.round(Number(image.dataset.points) * PIXELS_PER_POINT);
      image.setAttribute('width', String(Math.min(width, PAPER_WIDTH)));
      continue;
    }
    try {
      await image.decode();
      const fill = image.classList.contains('diagram-image--fill');
      const size = sizeOnPaper(image.naturalWidth, image.naturalHeight, fill);
      image.src = await asPng(image, size.width, size.height);
      image.setAttribute('width', String(size.width));
    } catch {
      // Its description stands there instead.
      image.removeAttribute('src');
    }
  }
  return root.innerHTML;
}
