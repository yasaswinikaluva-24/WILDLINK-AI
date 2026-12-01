/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        canopy: {
          950: "#07140F",
          900: "#0B1F17",
          800: "#123125",
          700: "#194534",
          600: "#215C45",
        },
        moss: {
          50: "#F4F7F4",
          100: "#E7EFEA",
          200: "#D0DFD6",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
};
