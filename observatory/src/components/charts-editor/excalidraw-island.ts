import "./excalidraw-globals";
import { CaptureUpdateAction, Excalidraw, hashElementsVersion, restoreElements, serializeAsJSON } from "@excalidraw/excalidraw";
import type { AppState, BinaryFiles, ExcalidrawImperativeAPI, ExcalidrawInitialDataState, LibraryItems } from "@excalidraw/excalidraw/types";
import type { OrderedExcalidrawElement } from "@excalidraw/excalidraw/element/types";
import "@excalidraw/excalidraw/index.css";
import "./excalidraw-island.css";
import { createElement } from "react";
import { createRoot } from "react-dom/client";

// The editor of a Chart: Excalidraw, a React island in the Vue application, in a chunk of its own that the
// Observatory loads only when a Chart opens (ADR 0034). It draws the Chart it is given, and tells each change as the
// content of the file it would write; when and how to write it is decided outside (lib/chart-saver.ts). Nothing of it
// reaches out of the Observatory: no collaboration, no link to share, no online library, no AI, no embedded page. An image
// inserted is kept in the file of the Chart, as Excalidraw keeps it; a library of shapes comes from a file of the Device
// (.excalidrawlib), and a Chart leaves as a PNG or SVG export, downloaded on the Device.

/** Where the Device keeps the library of shapes it imported: its own, for every Chart it opens, never on the server. */
const LIBRARY_KEY = "nebula.charts.library";

/** The library of shapes of this Device, or none when it has none or cannot tell. */
function readLibrary(): LibraryItems {
  try {
    const items: unknown = JSON.parse(localStorage.getItem(LIBRARY_KEY) ?? "[]");
    return Array.isArray(items) ? (items as LibraryItems) : [];
  } catch {
    return [];
  }
}

/** Keeps the library of shapes on this Device; a library too large for its storage is kept until the page closes. */
function keepLibrary(items: LibraryItems) {
  try {
    if (items.length === 0) localStorage.removeItem(LIBRARY_KEY);
    else localStorage.setItem(LIBRARY_KEY, JSON.stringify(items));
  } catch {
    // Full or refused storage: the library stays in the editor.
  }
}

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
  /** Shows the Chart of the content in place of the drawing, as the file now holds it: told as no change. */
  load(content: string): void;
  unmount(): void;
}

/**
 * What the drawing of a Chart is, apart from the view: a change of it alone is worth writing. Its images by their id
 * and the length of their data, so that an image replaced by another is a change, even as many as before.
 */
function drawingKey(elements: readonly OrderedExcalidrawElement[], appState: AppState, files: BinaryFiles): string {
  const images = Object.values(files)
    .map((image) => `${image.id}:${image.dataURL.length}`)
    .sort()
    .join(",");
  return `${hashElementsVersion(elements)}|${appState.viewBackgroundColor}|${appState.gridSize}|${images}`;
}

/** Mounts the editor in the element, on the Chart of the content. */
export function mountEditor(element: HTMLElement, options: EditorOptions): EditorHandle {
  const document = JSON.parse(options.content) as ExcalidrawInitialDataState;
  // The content of the file the drawing shows: told back as is while the drawing is that of the file.
  let file = options.content;
  let api: ExcalidrawImperativeAPI | null = null;
  // Whether a loaded drawing settles: the editor may tell it in more than one change (its files, then its elements),
  // each the drawing of the file, never one of the owner.
  let settling = false;
  const initialData: ExcalidrawInitialDataState = {
    elements: document.elements ?? [],
    appState: document.appState ?? {},
    files: document.files ?? {},
    libraryItems: readLibrary(),
    scrollToContent: true,
  };
  // The first drawing is that of the file: told back as the file holds it, so that opening a Chart never rewrites it.
  let opened: string | null = null;
  let last: string | null = null;
  const onChange = (elements: readonly OrderedExcalidrawElement[], appState: AppState, files: BinaryFiles) => {
    const key = drawingKey(elements, appState, files);
    if (settling) {
      opened = last = key;
      return;
    }
    if (opened === null) opened = key;
    if (key === last) return;
    const first = last === null;
    last = key;
    if (first) return;
    options.onChange(key === opened ? file : `${serializeAsJSON(elements, appState, files, "local")}\n`);
  };
  const root = createRoot(element);
  const render = ({ theme, langCode }: EditorSettings) =>
    root.render(
      createElement(Excalidraw, {
        initialData,
        onChange,
        excalidrawAPI: (handle: ExcalidrawImperativeAPI) => {
          api = handle;
        },
        onLibraryChange: keepLibrary,
        theme,
        langCode,
        aiEnabled: false,
        validateEmbeddable: () => false,
        UIOptions: {
          canvasActions: {
            toggleTheme: false,
            loadScene: false,
            saveToActiveFile: false,
            export: { saveFileToDisk: true },
            saveAsImage: true,
          },
          tools: { image: true },
        },
      }),
    );
  render(options);
  return {
    update: render,
    load: (content) => {
      if (api === null) return;
      const loaded = JSON.parse(content) as ExcalidrawInitialDataState;
      // The drawing is that of the file once it settles, as on opening: never told as a change, so never written back.
      file = content;
      settling = true;
      api.addFiles(Object.values(loaded.files ?? {}));
      api.updateScene({
        elements: restoreElements(loaded.elements ?? [], null),
        // What the drawing is apart from its elements, the defaults of Excalidraw when the file has none.
        appState: {
          viewBackgroundColor: loaded.appState?.viewBackgroundColor ?? "#ffffff",
          gridSize: loaded.appState?.gridSize ?? 20,
        },
        captureUpdate: CaptureUpdateAction.NEVER,
      });
      // Undoing would bring back the drawing of before: what the file no longer holds.
      api.history.clear();
      const loading = api;
      requestAnimationFrame(() =>
        requestAnimationFrame(() => {
          settling = false;
          opened = last = drawingKey(loading.getSceneElementsIncludingDeleted(), loading.getAppState(), loading.getFiles());
        }),
      );
    },
    unmount: () => root.unmount(),
  };
}
