/** Reads how loud each pitch range is, for the level meter. */
export function levelAnalyser(context) {
  const node = context.createAnalyser();
  node.fftSize = 512;
  node.smoothingTimeConstant = 0.6;
  return node;
}
