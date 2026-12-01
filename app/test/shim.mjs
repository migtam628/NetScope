// Node runtimes before 19 have no global `crypto`; give them the same one browsers have.
import { webcrypto } from "node:crypto";
globalThis.crypto ??= webcrypto;
