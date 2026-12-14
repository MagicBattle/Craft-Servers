import { useEffect, useRef } from 'react'

/** Keeps a box scrolled to the newest line, unless they scrolled up to read something. */
export function useFollow<T extends HTMLElement>() {
  const box = useRef<T>(null)
  const following = useRef(true)
  const lastTop = useRef(0)

  // no list at the end, so it runs after every render. the box might show up after the lines do
  useEffect(() => {
    if (box.current && following.current) box.current.scrollTop = box.current.scrollHeight
  })

  function onScroll() {
    const el = box.current!
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40
    // only going up counts as leaving the bottom. when lots of lines come in at once this
    // runs late, and just checking atBottom would think they scrolled away
    if (atBottom) following.current = true
    else if (el.scrollTop < lastTop.current) following.current = false
    lastTop.current = el.scrollTop
  }

  return { ref: box, onScroll }
}
