import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/react";
import { vi } from "vitest";

// A busy computer can take longer than the usual second.
configure({ asyncUtilTimeout: 5000 });

// Newer browsers return a promise from scrolling.
window.scrollTo = vi.fn(async () => {}) as typeof window.scrollTo;
window.scrollBy = vi.fn(async () => {}) as typeof window.scrollBy;
Element.prototype.scrollIntoView = async () => {};

// Use the browser's storage, even on Node versions that expose their own global.
const browserWindow = (
  globalThis as typeof globalThis & { jsdom: { window: Window } }
).jsdom.window;
Object.defineProperty(window, "localStorage", {
  configurable: true,
  get: () => browserWindow.localStorage,
});

// jsdom does not implement the native dialog lifecycle.
HTMLDialogElement.prototype.showModal = function () {
  this.setAttribute("open", "");
};
HTMLDialogElement.prototype.close = function () {
  this.removeAttribute("open");
};

// jsdom has no layout.
globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
Range.prototype.getBoundingClientRect = () => new DOMRect();
