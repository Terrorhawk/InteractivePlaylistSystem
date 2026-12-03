// Server clock on a monotonic timeline; use the least delayed recent measurement.
function createMonitorClock(monotonic = () => performance.now(), wall = () => Date.now()) {
  let offset = wall() - monotonic(), samples = [], synchronized = false;
  return {
    now: () => monotonic() + offset,
    get synchronized() { return synchronized; },
    sample(serverTime, sent, received) {
      const rtt = received - sent;
      if (![serverTime, sent, received].every(Number.isFinite) || rtt < 0 || rtt > 2000) return false;
      const value = serverTime - (sent + received) / 2;
      if (synchronized && Math.abs(value - offset) > 2000 && rtt < 250) samples = [];
      samples = samples.filter(sample => received - sample.at < 300000).slice(-11);
      samples.push({offset:value, rtt, at:received});
      offset = samples.reduce((best, sample) => sample.rtt < best.rtt ? sample : best).offset;
      synchronized = true;
      return true;
    }
  };
}
