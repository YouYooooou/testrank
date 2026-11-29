package io.testrank.maven;

import org.apache.maven.plugin.AbstractMojo;
import org.apache.maven.plugins.annotations.Mojo;
import org.apache.maven.plugins.annotations.Parameter;
import org.w3c.dom.Element;
import org.xml.sax.SAXException;
import org.xml.sax.helpers.DefaultHandler;

import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilder;
import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.parsers.ParserConfigurationException;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;

/** Summarizes the Surefire XML already present in the configured report directory. */
@Mojo(name = "report", threadSafe = true, requiresProject = true)
public final class ReportMojo extends AbstractMojo {
    private static final int MAX_REPORTS = 10_000;
    private static final long MAX_REPORT_BYTES = 16L * 1024 * 1024;

    @Parameter(property = "testrank.reportsDirectory", defaultValue = "${project.build.directory}/surefire-reports")
    private File reportsDirectory;

    @Parameter(property = "testrank.skip", defaultValue = "false")
    private boolean skip;

    @Override
    public void execute() {
        if (skip) {
            getLog().info("[TestRank] rapport: desactive");
            return;
        }
        Path directory = reportsDirectory.toPath();
        if (!Files.isDirectory(directory, LinkOption.NOFOLLOW_LINKS)) {
            getLog().warn("[TestRank] rapport indisponible (dossier Surefire absent).");
            return;
        }
        try {
            summarize(directory);
        } catch (IOException | ParserConfigurationException | SAXException | IllegalArgumentException problem) {
            getLog().warn("[TestRank] rapport indisponible (" + problem.getClass().getSimpleName() + ").");
        }
    }

    private void summarize(Path directory) throws IOException, ParserConfigurationException, SAXException {
        DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
        factory.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
        factory.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
        factory.setAttribute(XMLConstants.ACCESS_EXTERNAL_DTD, "");
        factory.setAttribute(XMLConstants.ACCESS_EXTERNAL_SCHEMA, "");
        factory.setXIncludeAware(false);
        DocumentBuilder parser = factory.newDocumentBuilder();
        parser.setErrorHandler(new DefaultHandler());

        int reports = 0;
        long tests = 0;
        long failures = 0;
        long errors = 0;
        long skipped = 0;
        try (DirectoryStream<Path> xmlFiles = Files.newDirectoryStream(directory, "TEST-*.xml")) {
            for (Path file : xmlFiles) {
                if (++reports > MAX_REPORTS || !Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS)
                        || Files.size(file) > MAX_REPORT_BYTES) {
                    throw new IOException("Unsupported Surefire report");
                }
                try (InputStream input = Files.newInputStream(file)) {
                    Element suite = parser.parse(input).getDocumentElement();
                    if (!"testsuite".equals(suite.getTagName())) {
                        throw new IllegalArgumentException("Expected one Surefire testsuite");
                    }
                    int suiteTests = count(suite, "tests");
                    int suiteFailures = count(suite, "failures");
                    int suiteErrors = count(suite, "errors");
                    int suiteSkipped = count(suite, "skipped");
                    if ((long) suiteFailures + suiteErrors + suiteSkipped > suiteTests) {
                        throw new IllegalArgumentException("Inconsistent Surefire counts");
                    }
                    tests += suiteTests;
                    failures += suiteFailures;
                    errors += suiteErrors;
                    skipped += suiteSkipped;
                }
            }
        }
        if (reports == 0) {
            getLog().warn("[TestRank] rapport indisponible (aucun XML Surefire).");
            return;
        }
        getLog().info("[TestRank] rapport: xml=" + reports + " tests=" + tests
                + " echecs=" + failures + " erreurs=" + errors + " ignores=" + skipped);
    }

    private static int count(Element suite, String name) {
        int value = Integer.parseInt(suite.getAttribute(name));
        if (value < 0) {
            throw new IllegalArgumentException("Negative Surefire count");
        }
        return value;
    }
}
