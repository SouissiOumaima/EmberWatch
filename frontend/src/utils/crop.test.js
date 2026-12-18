import { describe, expect, it } from 'vitest';
import { dataUrlBytes, squareCrop } from './crop.js';

describe('squareCrop', () => {
  it('takes the largest centred square', () => {
    expect(squareCrop(400, 300)).toEqual({ x: 50, y: 0, side: 300 });
    expect(squareCrop(300, 500)).toEqual({ x: 0, y: 100, side: 300 });
  });
  it('zooms in and moves to the edges without leaving the image', () => {
    expect(squareCrop(400, 300, 2)).toEqual({ x: 125, y: 75, side: 150 });
    expect(squareCrop(400, 300, 2, 1, -1)).toEqual({ x: 250, y: 0, side: 150 });
    expect(squareCrop(400, 300, 2, 5, 5)).toEqual({ x: 250, y: 150, side: 150 });
    expect(squareCrop(400, 300, 0.5).side).toBe(300); // never smaller than 1x
  });
});

describe('dataUrlBytes', () => {
  it('counts the decoded bytes', () => {
    expect(dataUrlBytes(`data:image/png;base64,${btoa('abc')}`)).toBe(3);
    expect(dataUrlBytes(`data:image/png;base64,${btoa('abcd')}`)).toBe(4);
    expect(dataUrlBytes(`data:image/png;base64,${btoa('abcde')}`)).toBe(5);
  });
});
