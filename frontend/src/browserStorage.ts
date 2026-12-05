/** Browser storage may be blocked or full. Neither should prevent planning. */
export function readStored(key:string):string|null {
  try { return localStorage.getItem(key); } catch { return null; }
}
export function writeStored(key:string,value:string):boolean {
  try { localStorage.setItem(key,value); return true; } catch { return false; }
}
