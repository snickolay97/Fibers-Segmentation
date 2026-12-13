// Synthetic control for test/test_imagej_mask_reference.py.
// Run via Plugins > Macros > Run in a fresh ImageJ process (target 1.54u9,
// imagej/ImageJ a376e43fad41a7337f7f01433c9673ed376b40e6).
// Use the default calibration origin, Y down, no global scale or density curve.
// No files are read or written. Keep the synthetic image, Results and Log open.
// Expected values are analytical predictions, not recorded ImageJ output.
requires("1.54");
if (nImages != 0 || nResults != 0 || isOpen("Results"))
    exit("Run this control in a fresh ImageJ process with an empty Results table.");

print("SoLoData synthetic control / ImageJ " + IJ.getFullVersion());
newImage("SoLoData synthetic 16-bit reference", "16-bit black", 12, 10, 1);
samples = newArray(0, 256, 511, 512, 1024, 2048, 2048, 4095, 8191, 16383, 32767, 65535);
for (k = 0; k < samples.length; k++)
    setPixel(4 + k % 3, 2 + floor(k / 3), samples[k]);

// Measure area ROIs directly. Do not threshold, trace particles, fill holes,
// invert Y, redirect the measurements, or convert the signal to eight bits.
saveSettings();
run("Set Measurements...", "area mean standard min centroid perimeter bounding shape feret's integrated median redirect=None decimal=9");
setVoxelSize(1, 1, 1, "pixel");
makeRectangle(4, 2, 3, 4);
run("Measure");
makeRectangle(4, 2, 2, 2);
run("Measure");
makeRectangle(0, 0, 1, 1);
run("Measure");
setVoxelSize(0.5, 0.25, 1, "um");
makeRectangle(4, 2, 3, 4);
run("Measure");
restoreSettings();

if (nResults != 4)
    exit("Expected four synthetic measurements.");

// Results row 1 (index 0): a 3 by 4 rectangle with one real zero.
// For area centroids, subtract 0.5 from X,Y to obtain SoLoData indices.
// Bounding box origins are already zero-based. The diagonal tie makes
// the Feret angle ambiguous: ImageJ chooses a diagonal, SoLoData stores null.
verify(0, "Area", 12);
verify(0, "BX", 4);
verify(0, "BY", 2);
verify(0, "Width", 3);
verify(0, "Height", 4);
verify(0, "X", 5.5);
verify(0, "Y", 4);
verify(0, "Perim.", 14);
verify(0, "Feret", 5);
verify(0, "MinFeret", 3);
verify(0, "Circ.", 4 * PI * 12 / 196);
verify(0, "Min", 0);
verify(0, "Max", 65535);
verify(0, "RawIntDen", 133370);
verify(0, "Mean", 133370 / 12);
verify(0, "Median", 2048);
verify(0, "StdDev", sqrt((5730802694 - 133370 * 133370 / 12) / 11));

// Row 2: ImageStatistics.calculateMedian takes the upper middle 16-bit
// sample [0, 256, 512, 1024]. SoLoData averages 256 and 512 to obtain 384.
verify(1, "RawIntDen", 1792);
verify(1, "Median", 512);
verify(1, "Mean", 448);

// Row 3: single pixel. ImageJ returns zero for the one-sample deviation.
// SoLoData leaves the sample standard deviation undefined for n=1.
verify(2, "Area", 1);
verify(2, "X", 0.5);
verify(2, "Y", 0.5);
verify(2, "RawIntDen", 0);
verify(2, "StdDev", 0);

// Row 4: anisotropic microscopy control. Distances are in micrometres.
// The physical rectangle is 1.5 by 1.0. IntDen = calibrated area * mean.
// SoLoData reports raw sums and computes circularity on the pixel grid.
verify(3, "Area", 1.5);
verify(3, "X", 2.75);
verify(3, "Y", 1);
verify(3, "Perim.", 5);
verify(3, "Feret", sqrt(3.25));
verify(3, "MinFeret", 1);
verify(3, "Circ.", 4 * PI * 1.5 / 25);
verify(3, "RawIntDen", 133370);
verify(3, "IntDen", 16671.25);
print("PASS: rows 1-3 in pixels, row 4 in micrometres. Synthetic rectangles only.");

function verify(index, heading, expected) {
    observed = getResult(heading, index);
    tolerance = 1e-9 * maxOf(1, abs(expected));
    if (isNaN(observed) || abs(observed - expected) > tolerance)
        exit("Reference mismatch at row " + (index + 1) + ", " + heading +
             ". Expected " + expected + ", observed " + observed);
}
