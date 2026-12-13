export { Vector3 } from "three/src/math/Vector3.js";
export { Matrix4 } from "three/src/math/Matrix4.js";
import {
  createIcons, Activity, ArrowDown, ChartColumn, ChartSpline, ChevronDown,
  CircleHelp, CirclePlay, Download, Eye, FileCheck2, FileSpreadsheet, Layers,
  Maximize, Minimize, Pause, Play, Scan, Settings2, SkipBack, SlidersHorizontal,
  Upload, Video, X, ZoomIn, ZoomOut,
} from "lucide";

const icons = {
  Activity, ArrowDown, ChartColumn, ChartSpline, ChevronDown, CircleHelp,
  CirclePlay, Download, Eye, FileCheck2, FileSpreadsheet, Layers, Maximize,
  Minimize, Pause, Play, Scan, Settings2, SkipBack, SlidersHorizontal, Upload,
  Video, X, ZoomIn, ZoomOut,
};

export function drawIcons() {
  createIcons({icons, attrs: {"stroke-width": 1.8, "aria-hidden": "true"}});
}
