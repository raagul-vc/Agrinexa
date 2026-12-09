/// <reference types="vite/client" />
/** UI feature flags. Module 5 (Plantation Network & Edge) is switched off for now: set VITE_ENABLE_MODULE_5=1 at build
 *  time (and AGRINEXA_ENABLE_MODULE_5=1 on the server) to bring it back. No Module 5 code is deleted. */
export const ENABLE_MODULE_5 = import.meta.env.VITE_ENABLE_MODULE_5 === "1";
