/** Per-frame values read outside React (the view cube), written by the render loop. */
import * as THREE from "three";

export const liveCamera = {
  view: new THREE.Matrix4(), // camera.matrixWorldInverse
};
