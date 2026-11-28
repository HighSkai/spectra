import "@fontsource/space-grotesk/400.css";
import "@fontsource/space-grotesk/500.css";
import "@fontsource/space-grotesk/600.css";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/500.css";
import "./styles/tokens.css";
import "./styles/app.css";
import { createRoot } from "react-dom/client";
import { App } from "./App";

// No StrictMode: the 3D layer creates imperative GPU objects (Spark, BVH) in effects,
// and double-mounting them in development only costs memory and bandwidth.
createRoot(document.getElementById("root")!).render(<App />);
