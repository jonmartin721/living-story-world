import { settings } from "../../testing/samples";
import { newlyAway, servicesOf } from "./services";

const drawing = { no_images: false, chapter_length: "short" as const };
const of = (changes: Partial<typeof settings>, options = drawing) =>
  servicesOf({ ...settings, ...changes }, options);
const local = (local_base_url: string) =>
  of({ text_provider: "local", local_base_url });

it("knows what writes and illustrates a chapter", () => {
  const changes = { text_provider: "gemini", image_provider: "comfyui" };
  const writer = { text_provider: "gemini", text_address: "" };
  expect(of(changes)).toEqual({
    ...writer,
    image_provider: "comfyui",
    image_address: settings.comfyui_base_url,
  });
  expect(of(changes, { ...drawing, no_images: true })).toEqual({
    ...writer,
    image_provider: "none",
    image_address: "",
  });
});

it.each([
  "http://127.0.0.1:11434/v1",
  "http://localhost:1234",
  "http://192.168.1.20:8080/v1",
  "http://172.20.0.4:8080",
  "http://100.101.7.8:8080",
  "http://media-server:8080",
  "http://desktop.tail1234.ts.net",
  "http://[::1]:8080",
  "nonsense",
])("takes %s for a server at home", (address) => {
  expect(newlyAway(of({}), local(address))).toBe("");
});

it("names every service that a chapter would now leave home for", () => {
  const away = local("https://api.example.com/v1");
  expect(newlyAway(of({}), away)).toBe("written by api.example.com");
  expect(newlyAway(away, local("https://other.example.com/v1"))).toBe(
    "written by other.example.com",
  );
  const painter = of({ image_provider: "openai" });
  expect(newlyAway(of({}), painter)).toBe("illustrated by OpenAI");
  // It gets the text only now.
  const both = of({ text_provider: "openai", image_provider: "openai" });
  expect(newlyAway(painter, both)).toBe("written by OpenAI");
  expect(newlyAway(of({}), both)).toBe("written and illustrated by OpenAI");
  const two = of({ text_provider: "gemini", image_provider: "openai" });
  expect(newlyAway(of({}), two)).toBe(
    "written by Google Gemini and illustrated by OpenAI",
  );
  expect(newlyAway(both, both)).toBe("");
  expect(newlyAway(both, of({}))).toBe("");
});
