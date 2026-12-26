/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        pitch: {
          950: "#060b14",
          900: "#0b1220",
          850: "#101a2d",
          800: "#16233b",
          700: "#20314f",
        },
        stadium: {
          400: "#34d399",
          500: "#10b981",
          600: "#059669",
        },
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "sans-serif"],
      },
      animation: {
        "ball-pop": "ballPop 0.32s cubic-bezier(0.22, 1, 0.36, 1)",
        "wicket-flash": "wicketFlash 0.65s ease-out",
      },
      keyframes: {
        ballPop: {
          "0%": { opacity: "0", transform: "translateY(-8px) scale(0.96)" },
          "100%": { opacity: "1", transform: "translateY(0) scale(1)" },
        },
        wicketFlash: {
          "0%": { boxShadow: "0 0 0 0 rgba(239, 68, 68, 0.7)" },
          "100%": { boxShadow: "0 0 0 14px rgba(239, 68, 68, 0)" },
        },
      },
    },
  },
  plugins: [],
};
