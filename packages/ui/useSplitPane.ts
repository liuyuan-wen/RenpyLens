import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type HTMLAttributes,
  type RefObject,
} from "react";

/** Pointer and keyboard resizing shared by application and plugin panes. */
export function useSplitPane({
  container,
  startPane,
  ratio,
  onChange,
  minStart,
  minEnd,
}: {
  container: RefObject<HTMLElement | null>;
  startPane: RefObject<HTMLElement | null>;
  ratio: number;
  onChange: (ratio: number) => void;
  minStart: number;
  minEnd: number;
}) {
  const drag = useRef<{
    startX: number;
    left: number;
    width: number;
    pointerId: number;
    handle: HTMLDivElement;
  } | null>(null);
  const [preview, setPreview] = useState<number | null>(null);
  const clamp = (left: number, width: number) =>
    Math.max(minStart, Math.min(width - minEnd, left)) / width;
  const release = useCallback(() => {
    const active = drag.current;
    drag.current = null;
    if (active?.handle.hasPointerCapture(active.pointerId))
      active.handle.releasePointerCapture(active.pointerId);
  }, []);
  const cancel = useCallback(() => {
    release();
    setPreview(null);
  }, [release]);
  useEffect(() => {
    window.addEventListener("blur", cancel);
    return () => {
      window.removeEventListener("blur", cancel);
      release();
    };
  }, [cancel, release]);
  const move = (event: React.PointerEvent<HTMLDivElement>, finish = false) => {
    const active = drag.current;
    if (!active || active.pointerId !== event.pointerId) return;
    const next = clamp(
      active.left + event.clientX - active.startX,
      active.width,
    );
    if (finish) {
      release();
      setPreview(null);
      if (event.clientX !== active.startX) onChange(next);
    } else setPreview(next);
  };
  const value = preview ?? ratio;
  const separator: HTMLAttributes<HTMLDivElement> = {
    role: "separator",
    tabIndex: 0,
    "aria-orientation": "vertical",
    "aria-valuemin": 0,
    "aria-valuemax": 100,
    "aria-valuenow": Math.round(value * 100),
    onPointerDown(event) {
      if (event.button !== 0) return;
      event.preventDefault();
      const width =
        container.current!.clientWidth - event.currentTarget.offsetWidth;
      const left = startPane.current!.getBoundingClientRect().width;
      event.currentTarget.setPointerCapture(event.pointerId);
      drag.current = {
        startX: event.clientX,
        left,
        width,
        pointerId: event.pointerId,
        handle: event.currentTarget,
      };
      setPreview(left / width);
    },
    onPointerMove: (event) => move(event),
    onPointerUp: (event) => move(event, true),
    onPointerCancel: cancel,
    onLostPointerCapture: cancel,
    onKeyDown(event) {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      const width =
        container.current!.clientWidth - event.currentTarget.offsetWidth;
      const left = startPane.current!.getBoundingClientRect().width;
      onChange(clamp(left + (event.key === "ArrowLeft" ? -10 : 10), width));
    },
  };
  return { ratio: value, dragging: preview !== null, separator };
}
