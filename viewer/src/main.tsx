import "@fontsource/jetbrains-mono/400.css";
import "./styles/tokens.css";
import "./styles/app.css";
import { createRoot } from "react-dom/client";
import { App } from "./App";

// No StrictMode: the 3D layer creates GPU objects (Spark, BVH) in effects; mounting twice only costs memory.
createRoot(document.getElementById("root")!).render(<App />);
