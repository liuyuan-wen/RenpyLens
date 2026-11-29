/** The same structured error survives native and iframe transports. */
export class ServiceError extends Error {
  constructor(value) {
    let parsed = value;
    if (typeof parsed === 'string') {
      try { parsed = JSON.parse(parsed); } catch { /* Native errors may be plain text. */ }
    }
    const error = parsed && typeof parsed === 'object' ? parsed : null;
    super(error?.message || String(value));
    this.name = 'ServiceError';
    this.code = error?.code || 'SERVICE_ERROR';
    this.details = error?.details ?? null;
  }
  toJSON() { return { code: this.code, message: this.message, details: this.details }; }
}
