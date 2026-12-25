import { type RefObject, useEffect } from "react";

const EDGE = 20; // Width of the bending rim, in pixels.
const SCALE = 0.5; // The map is drawn at half size.
let count = 0;

/** A picture whose colours tell the browser how far to bend the background at each pixel. */
function edgeMap(width: number, height: number): string {
  const radius = Math.min(30, height / 2);
  const canvas = document.createElement("canvas");
  canvas.width = width * SCALE;
  canvas.height = height * SCALE;
  const context = canvas.getContext("2d")!;
  const image = context.createImageData(canvas.width, canvas.height);
  let index = 0;
  for (let row = 0; row < canvas.height; row++) {
    for (let column = 0; column < canvas.width; column++, index += 4) {
      const x = column / SCALE - width / 2;
      const y = row / SCALE - height / 2;
      const cornerX = Math.abs(x) - width / 2 + radius;
      const cornerY = Math.abs(y) - height / 2 + radius;
      const outX = Math.max(cornerX, 0);
      const outY = Math.max(cornerY, 0);
      const length = Math.hypot(outX, outY);
      const distance = length + Math.min(Math.max(cornerX, cornerY), 0) - radius;
      const normalX = length ? outX / length : cornerX > cornerY ? 1 : 0;
      const normalY = length ? outY / length : cornerX > cornerY ? 0 : 1;
      const strength = Math.max(0, 1 + distance / EDGE) ** 2 * 127;
      image.data[index] = 128 - Math.sign(x) * normalX * strength;
      image.data[index + 1] = 128 - Math.sign(y) * normalY * strength;
      image.data[index + 2] = 128;
      image.data[index + 3] = 255;
    }
  }
  context.putImageData(image, 0, 0);
  return canvas.toDataURL();
}

/** Bends the background at the edge of a glass card, like real glass.
 *  Chromium only; other browsers keep the frosted glass from the stylesheet. */
export function useLens(target: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const element = target.current;
    if (!element || !("chrome" in window) || innerWidth <= 640) return;
    const id = `lens${count++}`;
    const holder = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    holder.setAttribute("class", "off");
    holder.setAttribute("width", "0");
    holder.setAttribute("height", "0");
    holder.setAttribute("aria-hidden", "true");
    document.body.append(holder);
    const observer = new ResizeObserver(() => {
      const { offsetWidth: width, offsetHeight: height } = element;
      if (width < 4 || height < 4) return;
      holder.innerHTML = `<filter id="${id}" x="0" y="0" width="${width}" height="${height}"
        filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB">
        <feImage href="${edgeMap(width, height)}" width="${width}" height="${height}" preserveAspectRatio="none" result="m"/>
        <feDisplacementMap in="SourceGraphic" in2="m" scale="70" xChannelSelector="R" yChannelSelector="G"/></filter>`;
      element.style.backdropFilter = `url(#${id}) blur(5px) saturate(1.6)`;
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
      holder.remove();
    };
  }, [target]);
}
