package testrank.phase;

import java.io.BufferedWriter;
import java.io.IOException;
import java.lang.management.ManagementFactory;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicLong;

/** Hook methods perform no file I/O and retain only bounded event records. */
public final class PhaseEvents {
    private static final long MAX_EVENTS = 100000;
    private static final ConcurrentLinkedQueue<Event> EVENTS = new ConcurrentLinkedQueue<Event>();
    private static final ConcurrentLinkedQueue<String> ERRORS = new ConcurrentLinkedQueue<String>();
    private static final ConcurrentLinkedQueue<Transformation> TRANSFORMS = new ConcurrentLinkedQueue<Transformation>();
    private static final AtomicLong SEQUENCE = new AtomicLong();
    private static final AtomicLong INVOCATIONS = new AtomicLong();
    private static final AtomicLong DROPPED = new AtomicLong();
    private static final AtomicLong ERROR_COUNT = new AtomicLong();
    private static final AtomicLong TRANSFORM_COUNT = new AtomicLong();
    private static final ThreadLocal<Context> CURRENT = new ThreadLocal<Context>();
    private static volatile boolean directSeen;
    private static volatile Path directory;
    private static long pid;

    private PhaseEvents() { }

    static void initialize(Path destination) throws Exception {
        directory = destination;
        String runtimeName = ManagementFactory.getRuntimeMXBean().getName();
        pid = Long.parseLong(runtimeName.substring(0, runtimeName.indexOf('@')));
        MessageDigest.getInstance("SHA-256").digest(new byte[0]);
        CURRENT.get();
        System.nanoTime();
        Runtime.getRuntime().addShutdownHook(new Thread(new Runnable() {
            public void run() { flush(); }
        }, "testrank-phase-flush"));
    }

    static void directSeen() { directSeen = true; }

    public static void begin(String method) {
        CURRENT.set(new Context(pid + "-" + INVOCATIONS.incrementAndGet(), method));
        mark("method_enter");
    }

    public static void end() {
        mark("method_return");
        // Clear only at the real normal return, never at a JUnit deadline.
        // Helpers called later by unrelated code must not inherit this token.
        CURRENT.remove();
    }

    public static void mark(String phase) {
        Context context = CURRENT.get();
        if (context == null) { return; }
        long sequence = SEQUENCE.incrementAndGet();
        if (sequence > MAX_EVENTS) { DROPPED.incrementAndGet(); return; }
        EVENTS.add(new Event(sequence, System.nanoTime(), Thread.currentThread().getId(), context, phase));
    }

    static void transformed(String classname, byte[] original, byte[] changed) throws Exception {
        if (TRANSFORM_COUNT.incrementAndGet() > 100) {
            error("Transformation record limit exceeded");
            return;
        }
        TRANSFORMS.add(new Transformation(classname, sha(original), sha(changed)));
    }

    static void error(String message) {
        long count = ERROR_COUNT.incrementAndGet();
        if (count <= 100) { ERRORS.add(message.substring(0, Math.min(message.length(), 1500))); }
        else if (count == 101) { ERRORS.add("Further instrumentation errors omitted"); }
    }

    private static String sha(byte[] bytes) throws Exception {
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(bytes);
        char[] result = new char[digest.length * 2];
        char[] hex = "0123456789abcdef".toCharArray();
        for (int index = 0; index < digest.length; index++) {
            result[index * 2] = hex[(digest[index] & 255) >>> 4];
            result[index * 2 + 1] = hex[digest[index] & 15];
        }
        return new String(result);
    }

    private static String quoted(String value) {
        StringBuilder out = new StringBuilder("\"");
        for (int index = 0; index < value.length(); index++) {
            char item = value.charAt(index);
            if (item == '\\' || item == '"') { out.append('\\').append(item); }
            else if (item < 32) {
                String hex = Integer.toHexString(item);
                out.append("\\u");
                for (int pad = hex.length(); pad < 4; pad++) { out.append('0'); }
                out.append(hex);
            } else { out.append(item); }
        }
        return out.append('"').toString();
    }

    private static void flush() {
        // No target in Maven/version probes: create no trace at all. A failed
        // DirectRequestTest transformation still publishes invalid health.
        if (!directSeen || (EVENTS.isEmpty() && ERRORS.isEmpty())) { return; }
        List<Event> events = new ArrayList<Event>(EVENTS);
        Collections.sort(events, new Comparator<Event>() {
            public int compare(Event left, Event right) { return Long.compare(left.sequence, right.sequence); }
        });
        Path output = directory.resolve("events-" + pid + ".json");
        try (BufferedWriter writer = Files.newBufferedWriter(output, StandardCharsets.UTF_8,
                StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE)) {
            writer.write("{\"schema_version\":1,\"kind\":\"testrank-phase-events\",\"pid\":" + pid);
            writer.write(",\"java_version\":" + quoted(System.getProperty("java.version"))
                + ",\"max_heap_bytes\":" + Runtime.getRuntime().maxMemory());
            writer.write(",\"dropped_events\":" + DROPPED.get() + ",\"instrumentation_errors\":[");
            boolean comma = false;
            for (String error : ERRORS) {
                if (comma) { writer.write(','); } writer.write(quoted(error)); comma = true;
            }
            writer.write("],\"transformations\":[");
            comma = false;
            for (Transformation transformation : TRANSFORMS) {
                if (comma) { writer.write(','); }
                writer.write("{\"classname\":" + quoted(transformation.classname)
                    + ",\"input_sha256\":" + quoted(transformation.input)
                    + ",\"output_sha256\":" + quoted(transformation.output) + "}");
                comma = true;
            }
            writer.write("],\"events\":[");
            comma = false;
            for (Event event : events) {
                if (comma) { writer.write(','); }
                writer.write("{\"sequence\":" + event.sequence + ",\"nano_time\":" + event.nanoTime
                    + ",\"thread_id\":" + event.thread + ",\"invocation_id\":" + quoted(event.context.id)
                    + ",\"method\":" + quoted(event.context.method) + ",\"phase\":" + quoted(event.phase) + "}");
                comma = true;
            }
            writer.write("]}\n");
        } catch (IOException failure) {
            // Never overwrite an earlier trace or convert a logging failure
            // into an exception in the test body. Missing trace is invalid.
            System.err.println("TestRank phase trace could not be published: " + failure);
        }
    }

    private static final class Context {
        final String id, method;
        Context(String id, String method) { this.id = id; this.method = method; }
    }
    private static final class Event {
        final long sequence, nanoTime, thread;
        final Context context;
        final String phase;
        Event(long sequence, long nanoTime, long thread, Context context, String phase) {
            this.sequence = sequence; this.nanoTime = nanoTime; this.thread = thread;
            this.context = context; this.phase = phase;
        }
    }
    private static final class Transformation {
        final String classname, input, output;
        Transformation(String classname, String input, String output) {
            this.classname = classname; this.input = input; this.output = output;
        }
    }
}
