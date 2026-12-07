/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Clean modern dark palette (Trophies Hunter-inspired)
        ink: {
          950: "#0a0d14",
          900: "#0e121b",
          850: "#121826",
          800: "#161d2e",
          700: "#1e2740",
          600: "#2a3654",
        },
        line: "#232c42",
        accent: {
          DEFAULT: "#5b8cff",
          soft: "#3a5bd0",
          // Second stop of the accent gradient (buttons, progress fill,
          // wordmark): a violet that keeps the blue reading as the brand hue
          // while giving flat surfaces something to travel across.
          violet: "#8b5cf6",
        },
        good: "#3ecf8e",
        warn: "#f0b429",
        muted: "#7c8aa5",
        faint: "#4d5a75",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "Segoe UI", "sans-serif"],
      },
      borderRadius: {
        card: "12px",
      },
      // One soft accent halo, used on hover lifts and on the primary button.
      // The 1px ring at 14% is what keeps the element from looking pasted on;
      // the wide drop is the actual glow.
      boxShadow: {
        glow: "0 0 0 1px rgba(91, 140, 255, 0.14), 0 12px 32px -12px rgba(91, 140, 255, 0.45)",
      },
      // No custom keyframes anymore: page/backdrop motion goes through
      // motion (see src/lib/motion.ts), so there is nothing to define here.
    },
  },
  plugins: [],
};
