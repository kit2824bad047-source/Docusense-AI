export default function Card({ children, className = '', hover = false, as: Tag = 'div' }) {
  return (
    <Tag
      className={`rounded-surface border border-slate-200/80 bg-white/90 p-6 shadow-surface backdrop-blur-sm transition-all duration-200 dark:border-slate-800/80 dark:bg-slate-900/80 ${
        hover
          ? 'hover:-translate-y-0.5 hover:border-indigo-300/60 hover:shadow-md dark:hover:border-indigo-700/50 dark:hover:shadow-indigo-950/30'
          : ''
      } ${className}`}
    >
      {children}
    </Tag>
  );
}
