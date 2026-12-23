export function LoadingSkeleton({
  rows = 3,
  cards = 0,
}: {
  rows?: number;
  cards?: number;
}) {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading content">
      {cards > 0 ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: cards }).map((_, idx) => (
            <div
              key={idx}
              className="h-28 animate-pulse rounded-2xl border border-[#2B2B42] bg-[#171725] p-5"
            >
              <div className="h-3 w-24 rounded bg-[#202032]" />
              <div className="mt-4 h-7 w-16 rounded bg-[#202032]" />
            </div>
          ))}
        </div>
      ) : null}
      {Array.from({ length: rows }).map((_, idx) => (
        <div
          key={idx}
          className="h-20 animate-pulse rounded-2xl border border-[#2B2B42] bg-[#171725] p-4"
        >
          <div className="h-4 w-48 rounded bg-[#202032]" />
          <div className="mt-3 h-3 w-72 max-w-full rounded bg-[#202032]" />
        </div>
      ))}
    </div>
  );
}
