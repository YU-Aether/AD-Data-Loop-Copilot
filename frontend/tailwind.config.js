/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        cockpit: {
          950: "#070B12",
          900: "#0B111C",
          850: "#0F1726",
          800: "#131D2E",
          700: "#1C2A40",
          600: "#283A55",
          500: "#3B5375",
        },
        accent: {
          DEFAULT: "#22D3EE",
          soft: "#164E63",
        },
        warn: "#F59E0B",
        danger: "#F43F5E",
        ok: "#34D399",
      },
      fontFamily: {
        mono: ["JetBrains Mono", "SFMono-Regular", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};
