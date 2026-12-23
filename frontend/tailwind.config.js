/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        studio: {
          bg: "#0D0D17",
          surface: "#171725",
          elevated: "#202032",
          border: "#2B2B42",
          purple: "#8B5CF6",
          cyan: "#22D3EE",
          text: "#F8FAFC",
          muted: "#94A3B8",
          success: "#22C55E",
          error: "#EF4444",
          warning: "#F59E0B",
        },
      },
      fontFamily: {
        sans: [
          "Inter",
          "Plus Jakarta Sans",
          "Segoe UI",
          "Noto Sans Telugu",
          "Nirmala UI",
          "system-ui",
          "-apple-system",
          "sans-serif",
        ],
        mono: ["JetBrains Mono", "Cascadia Code", "Consolas", "monospace"],
      },
      boxShadow: {
        glow: "0 0 28px -8px rgba(139, 92, 246, 0.38)",
      },
    },
  },
  plugins: [],
};
