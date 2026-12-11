import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { demoApi } from "./shared/demoApi.js";
import "./styles.css";

createRoot(document.getElementById("root")).render(<App demoApi={demoApi} />);
