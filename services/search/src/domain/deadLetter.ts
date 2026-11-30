const DEAD_LETTER_STATUS = {
  PENDING: "PENDING",
  RECONCILED: "RECONCILED",
} as const;

const DEAD_LETTER_OWNER = {
  NONE: "NONE",
  INDEXING: "INDEXING",
  PUBLICATION: "PUBLICATION",
} as const;

const DEAD_LETTER_REASON_CODE = {
  INVALID_MESSAGE: "INVALID_MESSAGE",
  RETRIES_EXHAUSTED: "RETRIES_EXHAUSTED",
  PUBLICATION_CONFLICT: "PUBLICATION_CONFLICT",
} as const;

type DeadLetterStatus =
  (typeof DEAD_LETTER_STATUS)[keyof typeof DEAD_LETTER_STATUS];

type DeadLetterOwner =
  (typeof DEAD_LETTER_OWNER)[keyof typeof DEAD_LETTER_OWNER];

type DeadLetterReasonCode =
  (typeof DEAD_LETTER_REASON_CODE)[keyof typeof DEAD_LETTER_REASON_CODE];

export { DEAD_LETTER_OWNER, DEAD_LETTER_REASON_CODE, DEAD_LETTER_STATUS };

export type { DeadLetterOwner, DeadLetterReasonCode, DeadLetterStatus };
