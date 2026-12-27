import type { Picture } from '../../lib/question-bank';

/** Pieces of a page, as large as they were on paper. */
export function Pictures({ pictures, label }: { pictures: Picture[]; label: string }) {
  return (
    <>
      {pictures.map(({ src, width }, index) => (
        <img
          key={index}
          src={src}
          alt={pictures.length > 1 ? `${label}, part ${index + 1}` : label}
          // For a Word file, which keeps this size as well.
          data-points={width}
          className="mt-1 block max-w-full rounded-sm bg-white"
          style={{ width: `${width}pt` }}
        />
      ))}
    </>
  );
}
