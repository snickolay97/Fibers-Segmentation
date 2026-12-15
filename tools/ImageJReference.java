/** Synthetic headless ImageJ control. Run with check_imagej_reference.py. */
import ij.IJ;
import ij.ImagePlus;
import ij.gui.Line;
import ij.gui.PointRoi;
import ij.gui.PolygonRoi;
import ij.gui.Roi;
import ij.io.FileSaver;
import ij.io.RoiDecoder;
import ij.io.RoiEncoder;
import ij.measure.Measurements;
import ij.measure.ResultsTable;
import ij.plugin.filter.Analyzer;
import ij.process.ByteProcessor;
import ij.process.FloatPolygon;
import ij.process.ShortProcessor;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.StringJoiner;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

public final class ImageJReference implements Measurements {
    private static final int WIDTH = 12, HEIGHT = 10;

    private static void measure() throws IOException {
        int[] samples = {0, 256, 511, 512, 1024, 2048, 2048, 4095, 8191, 16383, 32767, 65535};
        ShortProcessor pixels = new ShortProcessor(WIDTH, HEIGHT);
        for (int i = 0; i < samples.length; i++)
            pixels.set(4 + i % 3, 2 + i / 3, samples[i]);
        ImagePlus image = new ImagePlus("Synthetic", pixels);
        if (!new FileSaver(image).saveAsTiff(Path.of("synthetic.tif").toAbsolutePath().toString()))
            throw new IOException("Failed to save synthetic input");

        Roi[] rectangles = {new Roi(4, 2, 3, 4), new Roi(4, 2, 2, 2),
                            new Roi(0, 0, 1, 1), new Roi(4, 2, 3, 4)};
        int flags = AREA | MEAN | STD_DEV | MIN_MAX | CENTROID | PERIMETER | RECT | SHAPE_DESCRIPTORS
            | FERET | INTEGRATED_DENSITY | MEDIAN | CENTER_OF_MASS | MODE | SKEWNESS | KURTOSIS | ELLIPSE;
        ResultsTable table = new ResultsTable();
        Analyzer analyzer = new Analyzer(image, flags, table);
        for (int i = 0; i < rectangles.length; i++) {
            if (i == 3) {
                image.getCalibration().pixelWidth = 0.5;
                image.getCalibration().pixelHeight = 0.25;
                image.getCalibration().setUnit("um");
            }
            image.setRoi(rectangles[i]);
            analyzer.measure();
            Files.write(Path.of("rectangle-" + i + ".raw"), raster(rectangles[i]));
        }
        if (table.size() != rectangles.length) throw new AssertionError("Unexpected Analyzer row count");
        String[] fields = table.getHeadings();
        // Avoid precision loss from ResultsTable display formatting.
        try (var out = Files.newBufferedWriter(Path.of("imagej.tsv"))) {
            out.write(String.join("\t", fields) + "\n");
            for (int i = 0; i < table.size(); i++) {
                StringJoiner row = new StringJoiner("\t");
                for (String field : fields) row.add(Double.toString(table.getValue(field, i)));
                out.write(row + "\n");
            }
        }
    }

    private static byte[] raster(Roi roi) {
        ByteProcessor bitmap = new ByteProcessor(WIDTH, HEIGHT);
        bitmap.setValue(255);
        bitmap.fill(roi);
        return (byte[])bitmap.getPixels();
    }

    private static void compare(Roi expected, Roi actual) {
        String name = expected.getName();
        if (actual == null || expected.getType() != actual.getType() || !name.equals(actual.getName())
                || expected.getPosition() != actual.getPosition()
                || expected.getCPosition() != actual.getCPosition()
                || expected.getZPosition() != actual.getZPosition()
                || expected.getTPosition() != actual.getTPosition())
            throw new AssertionError("ROI kind, name or position changed for " + name);
        FloatPolygon a = expected.getFloatPolygon(), b = actual.getFloatPolygon();
        if (a.npoints != b.npoints) throw new AssertionError("Vertex count changed for " + name);
        for (int i = 0; i < a.npoints; i++)
            if (a.xpoints[i] != b.xpoints[i] || a.ypoints[i] != b.ypoints[i])
                throw new AssertionError("Vertex " + i + " changed for " + name);
        if (!Arrays.equals(raster(expected), raster(actual)))
            throw new AssertionError("Raster changed for " + name);
    }

    private static void exchange() throws IOException {
        Roi[] controls = {
            new PointRoi(4.25, 2.75), new Line(4.25, 3, 0, 7.5), new Roi(4, 2, 3, 4),
            new PolygonRoi(new int[]{4, 7, 4}, new int[]{1, 1, 4}, 3, Roi.POLYGON),
            new PolygonRoi(new int[]{1, 9, 8, 5, 1}, new int[]{1, 1, 7, 4, 7}, 5, Roi.POLYGON),
            new Roi(0, 0, 1, 1)
        };
        String[] names = {"Point", "Line", "Rectangle", "Triangle", "Concave", "Corner"};
        try (var in = new ZipFile("solodata.zip");
             var out = new ZipOutputStream(Files.newOutputStream(Path.of("imagej.zip")))) {
            if (in.size() != controls.length) throw new AssertionError("Missing ZIP entry");
            for (int i = 0; i < controls.length; i++) {
                Roi roi = controls[i];
                roi.setName(names[i]);
                if (i < 4) roi.setPosition(2, 3, 4);
                else if (i == 4) roi.setPosition(9);
                String file = names[i] + ".roi";
                compare(roi, new RoiDecoder("solodata-" + file).getRoi());
                try (var bytes = in.getInputStream(in.getEntry(file))) {
                    compare(roi, new RoiDecoder(bytes.readAllBytes(), file).getRoi());
                }
                Files.write(Path.of(names[i] + ".raw"), raster(roi));
                if (roi instanceof Line)
                    Files.writeString(Path.of("line-length-px.txt"), Double.toString(roi.getLength()));
                new RoiEncoder("imagej-" + file).write(roi);
                out.putNextEntry(new ZipEntry(file));
                new RoiEncoder(out).write(roi);
                out.closeEntry();
            }
        }
    }

    public static void main(String[] args) throws IOException {
        String version = IJ.getFullVersion();
        if (!"1.54u09".equals(version)) throw new AssertionError("Unexpected ImageJ version " + version);
        System.out.println("ImageJ " + version + ", Java " + System.getProperty("java.version"));
        measure();
        exchange();
    }
}
