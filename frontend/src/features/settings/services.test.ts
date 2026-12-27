import { settings } from "../../testing/samples";
import { servicesAway } from "./services";

const drawing = { no_images: false, chapter_length: "short" as const };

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
])("takes %s for a server at home", (local_base_url) => {
  const local = { ...settings, text_provider: "local", local_base_url };
  expect(servicesAway(local, drawing)).toEqual([]);
});

it("knows every service that a chapter leaves home for", () => {
  const hosted = {
    ...settings,
    text_provider: "local",
    local_base_url: "https://api.example.com/v1",
    image_provider: "horde",
  };
  expect(servicesAway(hosted, drawing)).toEqual([
    "api.example.com",
    "AI Horde",
  ]);
  expect(servicesAway(hosted, { ...drawing, no_images: true })).toEqual([
    "api.example.com",
  ]);
  const one = { ...settings, text_provider: "openai", image_provider: "openai" };
  expect(servicesAway(one, drawing)).toEqual(["OpenAI"]);
});
