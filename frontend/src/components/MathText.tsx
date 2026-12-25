import ReactMarkdown from 'react-markdown';
import rehypeKatex from 'rehype-katex';
import remarkMath from 'remark-math';
import 'katex/dist/katex.min.css';

const REMARK = [remarkMath];
const REHYPE = [rehypeKatex];

/** A short text with formulae between dollar signs. */
export function MathText({ children }: { children: string }) {
  return (
    <ReactMarkdown remarkPlugins={REMARK} rehypePlugins={REHYPE}>
      {children}
    </ReactMarkdown>
  );
}
