import type { Services } from "./types";

/** Nothing was sent, because Settings has other services now. They are the ones it would go to. */
export class ServicesChanged extends Error {
  constructor(
    message: string,
    readonly services: Partial<Services>,
  ) {
    super(message);
  }
}
