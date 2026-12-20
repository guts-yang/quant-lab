// @author panhaonan@myhexin.com
export function frameParentOrigin() {
  const origin = globalThis.origin ?? globalThis.location?.origin;
  // Opaque and file hosts require '*'; the receiver authenticates the frame and nonce.
  return origin && origin !== 'null' && !origin.startsWith('file:') ? origin : '*';
}
