export function BrandMark({ className = "w-8 h-8" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 36 36"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      {/* Crisp architectural CR Amber-Orange square seal */}
      <rect width="36" height="36" rx="7" fill="#F37021" />
      {/* Interlocking four-fold geometric lattice ("润格") */}
      <path
        d="M18 6.5L29.5 18L18 29.5L6.5 18L18 6.5Z"
        stroke="#FFFFFF"
        strokeOpacity="0.4"
        strokeWidth="1.2"
      />
      <path
        d="M11 18H15L17 12.5L19.6 23.5L21.5 18H25"
        stroke="#FFFFFF"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
