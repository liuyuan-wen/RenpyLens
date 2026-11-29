export class ServiceError extends Error {
  readonly code: string;
  readonly details: unknown;
  constructor(value: unknown);
  toJSON(): {code: string; message: string; details: unknown};
}
