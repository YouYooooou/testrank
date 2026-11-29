package testrank.phase;

import java.lang.instrument.ClassFileTransformer;
import java.lang.instrument.IllegalClassFormatException;
import java.security.ProtectionDomain;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

final class PhaseTransformer implements ClassFileTransformer {
    private static final String DIRECT = "org/littleshoot/proxy/DirectRequestTest";
    private static final String BOOTSTRAP = "org/littleshoot/proxy/impl/DefaultHttpProxyServer$DefaultHttpProxyServerBootstrap";
    private static final String UTILS = "org/littleshoot/proxy/impl/ProxyUtils";
    private static final String HTTP = "org/littleshoot/proxy/test/HttpClientUtil";
    private static final String EVENTS = "testrank/phase/PhaseEvents";
    private static final Set<String> TESTS = new HashSet<String>(Arrays.asList(
        "testAnswerBadRequestInsteadOfEndlessLoop", "testAnswerFromFilterShouldBeServed",
        "testHttpsShouldCancelConnection", "testAllowRequestToOriginServerWithOverride"));

    public byte[] transform(ClassLoader loader, String classname, Class<?> redefining,
                            ProtectionDomain domain, byte[] bytes) throws IllegalClassFormatException {
        if (!DIRECT.equals(classname) && !BOOTSTRAP.equals(classname) && !UTILS.equals(classname) && !HTTP.equals(classname)) {
            return null;
        }
        if (DIRECT.equals(classname)) { PhaseEvents.directSeen(); }
        try {
            ClassReader reader = new ClassReader(bytes);
            ClassWriter writer = new ClassWriter(reader, 0);
            Hooks hooks = new Hooks(classname, writer);
            reader.accept(hooks, 0); // Preserve original stack-map frame types.
            hooks.verify();
            byte[] changed = writer.toByteArray();
            PhaseEvents.transformed(classname.replace('/', '.'), bytes, changed);
            return changed;
        } catch (Exception failure) {
            PhaseEvents.error(classname.replace('/', '.') + ": " + failure.getClass().getName() + ": " + failure.getMessage());
            throw new IllegalClassFormatException("TestRank phase transformation failed for " + classname);
        }
    }

    private static final class Hooks extends ClassVisitor {
        private final String classname;
        private int methods, calls;

        Hooks(String classname, ClassVisitor delegate) { super(Opcodes.ASM9, delegate); this.classname = classname; }

        public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
            MethodVisitor original = super.visitMethod(access, name, descriptor, signature, exceptions);
            if ((access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) { return original; }
            String entry = null, exit = null;
            boolean test = DIRECT.equals(classname) && TESTS.contains(name) && "()V".equals(descriptor);
            boolean request = HTTP.equals(classname) && "performHttpRequest".equals(name)
                && "(Lorg/apache/http/impl/client/CloseableHttpClient;Lorg/apache/http/client/methods/HttpUriRequest;)Lorg/apache/http/HttpResponse;".equals(descriptor);
            if (test) { entry = "method_enter"; exit = "method_return"; }
            else if (BOOTSTRAP.equals(classname) && "start".equals(name)
                    && "()Lorg/littleshoot/proxy/HttpProxyServer;".equals(descriptor)) {
                entry = "proxy_start_enter"; exit = "proxy_start_exit";
            } else if (UTILS.equals(classname) && "getHostName".equals(name) && "()Ljava/lang/String;".equals(descriptor)) {
                entry = "hostname_enter"; exit = "hostname_exit";
            } else if (HTTP.equals(classname) && "performHttpGet".equals(name)
                    && "(Ljava/lang/String;Lorg/littleshoot/proxy/HttpProxyServer;)Lorg/apache/http/HttpResponse;".equals(descriptor)) {
                entry = "http_enter"; exit = "http_exit";
            } else if (HTTP.equals(classname) && "buildHttpClient".equals(name)
                    && "(Lorg/littleshoot/proxy/HttpProxyServer;)Lorg/apache/http/impl/client/CloseableHttpClient;".equals(descriptor)) {
                entry = "http_client_build_enter"; exit = "http_client_build_exit";
            }
            if (entry != null) { methods++; }
            if (entry == null && !request) { return original; }
            return new MethodHooks(original, name, entry, exit, test, request);
        }

        void verify() {
            int expected = DIRECT.equals(classname) ? 4 : HTTP.equals(classname) ? 2 : 1;
            if (methods != expected || (HTTP.equals(classname) && calls != 3)) {
                throw new IllegalArgumentException("Unexpected target method/callsite signatures (" + methods + "," + calls + ")");
            }
        }

        private final class MethodHooks extends MethodVisitor {
            private final String name, entry, exit;
            private final boolean test, request;
            MethodHooks(MethodVisitor delegate, String name, String entry, String exit, boolean test, boolean request) {
                super(Opcodes.ASM9, delegate); this.name = name; this.entry = entry; this.exit = exit;
                this.test = test; this.request = request;
            }
            private void mark(String phase) {
                super.visitLdcInsn(phase);
                super.visitMethodInsn(Opcodes.INVOKESTATIC, EVENTS, "mark", "(Ljava/lang/String;)V", false);
            }
            public void visitCode() {
                super.visitCode();
                if (test) {
                    super.visitLdcInsn(name);
                    super.visitMethodInsn(Opcodes.INVOKESTATIC, EVENTS, "begin", "(Ljava/lang/String;)V", false);
                } else if (entry != null) { mark(entry); }
            }
            public void visitInsn(int opcode) {
                if (exit != null && opcode >= Opcodes.IRETURN && opcode <= Opcodes.RETURN) {
                    if (test) { super.visitMethodInsn(Opcodes.INVOKESTATIC, EVENTS, "end", "()V", false); }
                    else { mark(exit); }
                }
                super.visitInsn(opcode); // ATHROW gets no synthetic normal exit.
            }
            public void visitMethodInsn(int opcode, String owner, String called, String descriptor, boolean isInterface) {
                String prefix = null;
                if (request && opcode == Opcodes.INVOKEVIRTUAL && "org/apache/http/impl/client/CloseableHttpClient".equals(owner)) {
                    if ("execute".equals(called) && "(Lorg/apache/http/client/methods/HttpUriRequest;)Lorg/apache/http/client/methods/CloseableHttpResponse;".equals(descriptor)) {
                        prefix = "http_execute";
                    } else if ("close".equals(called) && "()V".equals(descriptor)) { prefix = "http_client_close"; }
                } else if (request && opcode == Opcodes.INVOKESTATIC && "org/apache/http/util/EntityUtils".equals(owner)
                        && "consume".equals(called) && "(Lorg/apache/http/HttpEntity;)V".equals(descriptor)) {
                    prefix = "http_consume";
                }
                if (prefix != null) { mark(prefix + "_enter"); calls++; }
                super.visitMethodInsn(opcode, owner, called, descriptor, isInterface);
                if (prefix != null) { mark(prefix + "_exit"); }
            }
            public void visitMaxs(int maxStack, int maxLocals) { super.visitMaxs(maxStack + 2, maxLocals); }
        }
    }
}
