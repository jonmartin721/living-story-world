import type { Services } from "./types";

/** A chapter was not started, because Settings has other services now. */
export class ServicesChanged extends Error {
  constructor(
    message: string,
    readonly services: Services,
  ) {
    super(message);
  }
}
