/** An original drawing: a small shop answering a customer. Decoration only. */
export function SignInArt() {
  return (
    <svg className="art" viewBox="0 0 440 320" aria-hidden="true" focusable="false">
      <circle cx="220" cy="170" r="140" fill="#1b4a54" />
      {/* the shop */}
      <path d="M60 150h170v130H60z" fill="#eef2f2" />
      <path d="M50 110h190l14 40H36z" fill="#f0b323" />
      <path
        d="M36 150c0 22 37 22 37 0 0 22 37 22 37 0 0 22 37 22 37 0 0 22 37 22 37 0 0 22 35 22 35 0 0 22 35 22 35 0z"
        fill="#d7432b"
      />
      <path d="M84 200h52v80H84z" fill="#12343b" />
      <circle cx="125" cy="242" r="4" fill="#f0b323" />
      <path d="M154 200h54v44h-54z" fill="#9fc6c9" />
      <path d="M181 200v44M154 222h54" stroke="#eef2f2" strokeWidth="4" />
      <path d="M30 280h380" stroke="#6f9ba2" strokeWidth="5" strokeLinecap="round" />
      {/* a question and its answer */}
      <path
        d="M250 50h150a14 14 0 0 1 14 14v44a14 14 0 0 1-14 14h-96l-26 22v-22h-28a14 14 0 0 1-14-14V64a14 14 0 0 1 14-14z"
        fill="#fff"
      />
      <path d="M258 76h128M258 98h86" stroke="#7b9296" strokeWidth="8" strokeLinecap="round" />
      <path
        d="M270 160h140a14 14 0 0 1 14 14v52a14 14 0 0 1-14 14h-20v22l-28-22h-92a14 14 0 0 1-14-14v-52a14 14 0 0 1 14-14z"
        fill="#d9ebe8"
      />
      <path d="M278 184h122M278 204h122M278 222h70" stroke="#1f7a6d" strokeWidth="7" strokeLinecap="round" />
      <circle cx="404" cy="156" r="20" fill="#2e8b57" />
      <path
        d="M395 156l6 6 12-13"
        fill="none"
        stroke="#fff"
        strokeWidth="5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
