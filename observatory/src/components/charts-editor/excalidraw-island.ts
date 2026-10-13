import "./excalidraw-globals";
import { Excalidraw, hashElementsVersion, serializeAsJSON } from "@excalidraw/excalidraw";
import type { AppState, BinaryFiles, ExcalidrawInitialDataState } from "@excalidraw/excalidraw/types";
import type { OrderedExcalidrawElement } from "@excalidraw/excalidraw/element/types";
import "@excalidraw/excalidraw/index.css";
import "./excalidraw-island.css";
import { createElement } from "react";
import { createRoot } from "react-dom/client";

// The editor of a Chart: Excalidraw, a React island in the Vue application, in a chunk of its own that the
// Observatory loads only when a Chart opens (ADR 0034). It draws the Chart it is given, and tells each change as the
// content of the file it would write; when and how to write it is decided outside (lib/chart-saver.ts). Nothing of it
// reaches out of the Observatory: no collaboration, no link to share, no online library, no AI, no embedded page.

export type EditorTheme = "light" | "dark";

export interface EditorSettings {
  theme: EditorTheme;
  /** A language of Excalidraw: en, fr-FR, es-ES, de-DE. */
  langCode: string;
}

export interface EditorOptions extends EditorSettings {
  /** The Chart as the file holds it. */
  content: string;
  /** Called with the content of the Chart as the editor would write it, once the drawing changed. */
  onChange: (content: string) => void;
}

export interface EditorHandle {
  /** Follows the theme and the language of the Observatory. */
  update(settings: EditorSettings): void;
  unmount(): void;
}

/** What the drawing of a Chart is, apart from the view: a change of it alone is worth writing. */
function drawingKey(elements: readonly OrderedExcalidrawElement[], appState: AppState, files: BinaryFiles): string {
  return `${hashElementsVersion(elements)}|${appState.viewBackgroundColor}|${appState.gridSize}|${Object.keys(files).length}`;
}

/** Mounts the editor in the element, on the Chart of the content. */
export function mountEditor(element: HTMLElement, options: EditorOptions): EditorHandle {
  const document = JSON.parse(options.content) as ExcalidrawInitialDataState;
  const initialData: ExcalidrawInitialDataState = {
    elements: document.elements ?? [],
    appState: document.appState ?? {},
    files: document.files ?? {},
    scrollToContent: true,
  };
  // The first drawing is that of the file: told back as the file holds it, so that opening a Chart never rewrites it.
  let opened: string | null = null;
  let last: string | null = null;
  const onChange = (elements: readonly OrderedExcalidrawElement[], appState: AppState, files: BinaryFiles) => {
    const key = drawingKey(elements, appState, files);
    if (opened === null) opened = key;
    if (key === last) return;
    const first = last === null;
    last = key;
    if (first) return;
    options.onChange(key === opened ? options.content : `${serializeAsJSON(elements, appState, files, "local")}\n`);
  };
  const root = createRoot(element);
  const render = ({ theme, langCode }: EditorSettings) =>
    root.render(
      createElement(Excalidraw, {
        initialData,
        onChange,
        theme,
        langCode,
        aiEnabled: false,
        validateEmbeddable: () => false,
        UIOptions: {
          canvasActions: { toggleTheme: false, loadScene: false, saveToActiveFile: false, export: { saveFileToDisk: true } },
        },
      }),
    );
  render(options);
  return {
    update: render,
    unmount: () => root.unmount(),
  };
}
