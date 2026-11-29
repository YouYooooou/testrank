package testrank.phase;

import java.lang.instrument.Instrumentation;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;

/** Optional premain agent: no attach, retransformation, or source edits. */
public final class PhaseAgent {
    private PhaseAgent() { }

    public static void premain(String arguments, Instrumentation instrumentation) throws Exception {
        if (arguments == null || arguments.length() == 0) {
            throw new IllegalArgumentException("Phase agent requires an absolute existing event directory");
        }
        Path directory = Paths.get(arguments);
        if (!directory.isAbsolute() || !Files.isDirectory(directory)) {
            throw new IllegalArgumentException("Phase-agent event directory must be absolute and exist");
        }
        PhaseEvents.initialize(directory.toRealPath());
        // Initialize the logger and ASM's basic machinery outside a JUnit body.
        ClassWriter warmup = new ClassWriter(0);
        warmup.visit(Opcodes.V1_7, Opcodes.ACC_PUBLIC, "testrank/phase/Warmup", null, "java/lang/Object", null);
        warmup.visitEnd();
        new ClassReader(warmup.toByteArray()).getClassName();
        instrumentation.addTransformer(new PhaseTransformer(), false);
    }
}
