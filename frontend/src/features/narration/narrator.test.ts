import type { NarrationPart, SpokenPart } from "../../api/types";
import { FakeAudio } from "../../testing/fakeAudio";
import { Narrator } from "./narrator";

const parts: NarrationPart[] = [
  { paragraph: 0, sentences: ["One.", "Two."] },
  { paragraph: 0, sentences: ["Three."] },
  { paragraph: 1, sentences: ["Four."] },
];
const longParts = Array.from({ length: 8 }, (_, paragraph) => ({
  paragraph,
  sentences: ["One."],
}));
const settle = () => new Promise((resolve) => setTimeout(resolve));

/** A speech server that answers when it is told to. */
function start(chapter = parts) {
  const audio = new FakeAudio();
  const asked: {
    index: number;
    answer: (spoken?: Partial<SpokenPart>) => Promise<void>;
    fail: (message: string) => Promise<void>;
  }[] = [];
  const narrator = new Narrator(
    {
      getParts: async () => chapter,
      speak: (index) =>
        new Promise((resolve, reject) =>
          asked.push({
            index,
            answer: (spoken) => {
              resolve({ audio: `${index}.mp3`, starts: null, ...spoken });
              return settle().then(() => {});
            },
            fail: (message) => {
              reject(new Error(message));
              return settle().then(() => {});
            },
          }),
        ),
    },
    audio as unknown as HTMLAudioElement,
    async () => audio.duration,
  );
  const answerAll = async () => {
    for (let next = 0; next < asked.length; next++) await asked[next].answer();
  };
  return { audio, asked, narrator, answerAll };
}

it("plays the first part while it asks for the next one", async () => {
  const { audio, asked, narrator } = start();
  await narrator.open();
  expect(narrator.getState()).toMatchObject({ playing: true, waiting: true });
  expect(asked.map(({ index }) => index)).toEqual([0]);

  await asked[0].answer();
  expect(audio.src).toBe("0.mp3");
  expect(audio.paused).toBe(false);
  expect(narrator.getState().waiting).toBe(false);
  expect(asked.map(({ index }) => index)).toEqual([0, 1]);

  audio.playTo(10);
  expect(narrator.getState()).toMatchObject({ playing: true, waiting: true });
  await asked[1].answer();
  expect(audio.src).toBe("1.mp3");
  await asked[2].answer();
  audio.playTo(10);
  audio.playTo(10);
  expect(audio.src).toBe("2.mp3");
  expect(narrator.getState()).toMatchObject({ playing: false, time: 30 });
  narrator.play();
  expect(audio.src).toBe("0.mp3");
  expect(asked).toHaveLength(3);
});

it("knows which sentence is being read", async () => {
  const { audio, asked, narrator } = start();
  await narrator.open();
  await asked[0].answer({ starts: [0, 7] });
  audio.playTo(6);
  expect(narrator.getState().sentence).toBe(0);
  audio.playTo(7);
  expect(narrator.getState().sentence).toBe(1);
  await asked[1].answer();
  audio.playTo(10);
  expect(narrator.getState().sentence).toBe(2);
});

it("estimates the sentence when the server does not time its words", async () => {
  const { audio, asked, narrator } = start();
  await narrator.open();
  await asked[0].answer();
  audio.playTo(4);
  expect(narrator.getState().sentence).toBe(0);
  audio.playTo(6);
  expect(narrator.getState().sentence).toBe(1);
});

it("skips by paragraph and goes to any point in the chapter", async () => {
  const { audio, narrator, answerAll } = start();
  await narrator.open();
  await answerAll();
  narrator.skip(1);
  expect(audio.src).toBe("2.mp3");
  narrator.skip(1);
  expect(audio.src).toBe("2.mp3");
  audio.playTo(5);
  narrator.skip(-1);
  expect(audio).toMatchObject({ src: "2.mp3", currentTime: 0 });
  narrator.skip(-1);
  expect(audio.src).toBe("0.mp3");
  narrator.seek(14);
  expect(audio).toMatchObject({ src: "1.mp3", currentTime: 4 });
  expect(narrator.getState().time).toBe(14);
  narrator.seek(999);
  expect(audio).toMatchObject({ src: "2.mp3", currentTime: 10 });
});

it("asks for a part that was skipped to before the ones in between", async () => {
  const { audio, asked, narrator } = start();
  await narrator.open();
  await asked[0].answer();
  narrator.skip(1);
  expect(audio.paused).toBe(true);
  await asked[1].answer();
  expect(asked[2].index).toBe(2);
  narrator.pause();
  await asked[2].answer();
  expect(audio).toMatchObject({ src: "2.mp3", paused: true });
});

it("stops with the reason when a part fails and tries again on Play", async () => {
  const { audio, asked, narrator } = start();
  await narrator.open();
  await asked[0].fail("Not answering");
  expect(narrator.getState()).toMatchObject({
    playing: false,
    waiting: false,
    error: "Not answering",
  });
  narrator.play();
  expect(narrator.getState().error).toBe("");
  await asked[1].answer();
  expect(audio.paused).toBe(false);

  // The part being played is not interrupted by a later one.
  await asked[2].fail("Not answering");
  expect(narrator.getState()).toMatchObject({ playing: true, error: "" });
  audio.playTo(10);
  await asked[3].answer();
  expect(audio).toMatchObject({ src: "1.mp3", paused: false });
});

it("reads on from the same sentence in another voice", async () => {
  const { audio, asked, narrator } = start();
  await narrator.open();
  await asked[0].answer({ starts: [0, 7] });
  audio.playTo(8);
  narrator.changeVoice();
  expect(audio.paused).toBe(true);
  await asked[2].answer({ audio: "new.mp3", starts: [0, 5] });
  expect(audio).toMatchObject({
    src: "new.mp3",
    currentTime: 5,
    paused: false,
  });
  await asked[1].answer({ audio: "old.mp3" });
  await asked[3].answer({ audio: "newer.mp3" });
  audio.playTo(10);
  expect(audio.src).toBe("newer.mp3");
});

it("starts over in another voice once the chapter has ended", async () => {
  const { audio, asked, narrator, answerAll } = start();
  await narrator.open();
  await answerAll();
  narrator.skip(1);
  audio.playTo(10);
  narrator.changeVoice();
  await asked[3].answer({ audio: "new.mp3" });
  expect(asked[3].index).toBe(0);
  expect(audio.paused).toBe(true);
  narrator.play();
  expect(audio).toMatchObject({ src: "new.mp3", currentTime: 0 });
});

it("asks again for a recording that is gone", async () => {
  const { audio, asked, narrator, answerAll } = start();
  await narrator.open();
  await answerAll();
  audio.pause();
  const play = audio.play;
  audio.play = async () => {
    throw new DOMException("No supported source", "NotSupportedError");
  };
  narrator.play();
  await settle();
  expect(narrator.getState()).toMatchObject({
    playing: false,
    error: "The recording could not be played.",
  });
  audio.play = play;
  narrator.play();
  expect(asked[3].index).toBe(0);
  await asked[3].answer({ audio: "again.mp3" });
  expect(audio).toMatchObject({ src: "again.mp3", paused: false });
});

it("asks for a few parts ahead, and for none while it is paused", async () => {
  const { audio, asked, narrator, answerAll } = start(longParts);
  await narrator.open();
  await answerAll();
  expect(asked.map(({ index }) => index)).toEqual([0, 1, 2, 3]);
  narrator.pause();
  narrator.skip(1);
  await settle();
  expect(asked).toHaveLength(4);
  narrator.changeVoice();
  await asked[4].answer();
  expect(asked[4].index).toBe(1);
  expect(asked).toHaveLength(5);
  narrator.play();
  await asked[5].answer();
  expect(audio.paused).toBe(false);
  expect(asked.slice(5).map(({ index }) => index)).toEqual([2, 3]);
});

it("pauses and stays silent after it is closed", async () => {
  const { audio, asked, narrator } = start();
  await narrator.open();
  await asked[0].answer();
  audio.pause();
  expect(narrator.getState().playing).toBe(false);
  narrator.play();
  narrator.close();
  expect(audio).toMatchObject({ src: "", paused: true });
  await asked[1].answer();
  expect(asked).toHaveLength(2);
});
