"""Build/run only tiny Java fixtures; no Maven or upstream code is executed."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from ml.instrumentation.phase_agent import build_phase_agent


ROOT = Path(__file__).resolve().parents[2]
JDK = ROOT / 'data/processed/tools/temurin8/jdk8u504-b01'
ASM = Path.home() / '.m2/repository/org/ow2/asm/asm/9.7.1/asm-9.7.1.jar'
NORMAL_PHASES = [
    'method_enter', 'proxy_start_enter', 'hostname_enter', 'hostname_exit', 'proxy_start_exit',
    'http_enter', 'http_client_build_enter', 'http_client_build_exit',
    'http_execute_enter', 'http_execute_exit', 'http_consume_enter', 'http_consume_exit',
    'http_client_close_enter', 'http_client_close_exit', 'http_exit', 'method_return',
]


SOURCES = {
    'org/littleshoot/proxy/HttpProxyServer.java': '''package org.littleshoot.proxy;
public interface HttpProxyServer { }
''',
    'org/littleshoot/proxy/impl/ProxyUtils.java': '''package org.littleshoot.proxy.impl;
public class ProxyUtils {
 public static String getHostName() {
  if (Boolean.getBoolean("fixture.hostname.fail")) { throw new IllegalStateException("hostname fixture"); }
  return "fixture";
 }
}
''',
    'org/littleshoot/proxy/impl/DefaultHttpProxyServer.java': '''package org.littleshoot.proxy.impl;
import org.littleshoot.proxy.HttpProxyServer;
public class DefaultHttpProxyServer {
 public static class DefaultHttpProxyServerBootstrap {
  public HttpProxyServer start() {
   ProxyUtils.getHostName();
   return new HttpProxyServer() { };
  }
 }
}
''',
    'org/apache/http/HttpEntity.java': '''package org.apache.http;
public class HttpEntity { }
''',
    'org/apache/http/HttpResponse.java': '''package org.apache.http;
public interface HttpResponse { HttpEntity getEntity(); }
''',
    'org/apache/http/client/methods/HttpUriRequest.java': '''package org.apache.http.client.methods;
public interface HttpUriRequest { }
''',
    'org/apache/http/client/methods/HttpGet.java': '''package org.apache.http.client.methods;
public class HttpGet implements HttpUriRequest { public HttpGet(String url) { } }
''',
    'org/apache/http/client/methods/CloseableHttpResponse.java': '''package org.apache.http.client.methods;
import org.apache.http.HttpResponse;
import org.apache.http.HttpEntity;
public class CloseableHttpResponse implements HttpResponse {
 public HttpEntity getEntity() { return new HttpEntity(); }
}
''',
    'org/apache/http/impl/client/CloseableHttpClient.java': '''package org.apache.http.impl.client;
import java.io.Closeable;
import java.io.IOException;
import org.apache.http.client.methods.HttpUriRequest;
import org.apache.http.client.methods.CloseableHttpResponse;
public class CloseableHttpClient implements Closeable {
 public CloseableHttpResponse execute(HttpUriRequest request) throws IOException {
  if (Boolean.getBoolean("fixture.execute.fail")) { throw new IOException("execute fixture"); }
  return new CloseableHttpResponse();
 }
 public void close() throws IOException {
  if (Boolean.getBoolean("fixture.close.fail")) { throw new IOException("close fixture"); }
 }
}
''',
    'org/apache/http/util/EntityUtils.java': '''package org.apache.http.util;
import java.io.IOException;
import org.apache.http.HttpEntity;
public class EntityUtils {
 public static void consume(HttpEntity entity) throws IOException {
  if (Boolean.getBoolean("fixture.consume.fail")) { throw new IOException("consume fixture"); }
 }
}
''',
    'org/littleshoot/proxy/test/HttpClientUtil.java': '''package org.littleshoot.proxy.test;
import java.io.IOException;
import org.apache.http.HttpResponse;
import org.apache.http.HttpEntity;
import org.apache.http.client.methods.HttpGet;
import org.apache.http.client.methods.HttpUriRequest;
import org.apache.http.impl.client.CloseableHttpClient;
import org.apache.http.util.EntityUtils;
import org.littleshoot.proxy.HttpProxyServer;
public class HttpClientUtil {
 public static HttpResponse performHttpGet(String url, HttpProxyServer proxy) {
  CloseableHttpClient http = buildHttpClient(proxy);
  HttpGet get = new HttpGet(url);
  return performHttpRequest(http, get);
 }
 private static CloseableHttpClient buildHttpClient(HttpProxyServer proxy) { return new CloseableHttpClient(); }
 private static HttpResponse performHttpRequest(CloseableHttpClient client, HttpUriRequest request) {
  try {
   HttpResponse response = client.execute(request);
   HttpEntity entity = response.getEntity();
   EntityUtils.consume(entity);
   client.close();
   return response;
  } catch (IOException failure) { throw new RuntimeException("HTTP fixture", failure); }
 }
}
''',
    'org/littleshoot/proxy/DirectRequestTest.java': '''package org.littleshoot.proxy;
import org.littleshoot.proxy.impl.DefaultHttpProxyServer.DefaultHttpProxyServerBootstrap;
import org.littleshoot.proxy.test.HttpClientUtil;
public class DirectRequestTest {
 public void testAnswerBadRequestInsteadOfEndlessLoop() { body(); }
 public void testAnswerFromFilterShouldBeServed() { body(); }
 public void testHttpsShouldCancelConnection() { body(); }
 public void testAllowRequestToOriginServerWithOverride() { body(); }
 private void body() {
  for (int index=0; index<Integer.getInteger("fixture.iterations", 1); index++) {
   HttpProxyServer proxy = new DefaultHttpProxyServerBootstrap().start();
   HttpClientUtil.performHttpGet("http://not-a-real-request.invalid/", proxy);
  }
 }
}
''',
    'FixtureMain.java': '''import org.littleshoot.proxy.DirectRequestTest;
public class FixtureMain {
 public static void main(String[] args) throws Exception {
  if (args[0].equals("none")) { System.out.println("no target"); return; }
  DirectRequestTest test = new DirectRequestTest();
  test.testAnswerBadRequestInsteadOfEndlessLoop();
  if (args[0].equals("twice")) { test.testAnswerFromFilterShouldBeServed(); }
  if (args[0].equals("after")) {
   org.littleshoot.proxy.impl.ProxyUtils.getHostName();
   org.littleshoot.proxy.test.HttpClientUtil.performHttpGet("fixture", null);
  }
  System.out.println("fixture done " + System.getProperty("fixture.preserved", "absent"));
 }
}
''',
    'ChildLoaderMain.java': '''import java.io.File;
import java.net.URL;
import java.net.URLClassLoader;
public class ChildLoaderMain {
 public static void main(String[] args) throws Exception {
  URLClassLoader loader = new URLClassLoader(new URL[] { new File(args[0]).toURI().toURL() }, ClassLoader.getSystemClassLoader()) {
   protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
    if (name.startsWith("org.littleshoot.") || name.startsWith("org.apache.http.")) {
     synchronized (getClassLoadingLock(name)) {
      Class<?> type = findLoadedClass(name);
      if (type == null) { type = findClass(name); }
      if (resolve) { resolveClass(type); }
      return type;
     }
    }
    return super.loadClass(name, resolve);
   }
  };
  Class<?> type = loader.loadClass("org.littleshoot.proxy.DirectRequestTest");
  type.getMethod("testAnswerBadRequestInsteadOfEndlessLoop").invoke(type.newInstance());
  loader.close();
 }
}
''',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PhaseAgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.javac = JDK / 'bin' / ('javac.exe' if os.name == 'nt' else 'javac')
        cls.java = JDK / 'bin' / ('java.exe' if os.name == 'nt' else 'java')
        if not cls.javac.is_file() or not ASM.is_file():
            raise unittest.SkipTest('Local JDK8 and cached ASM9.7.1 are required for the optional agent tests')
        cls.temporary = tempfile.TemporaryDirectory(prefix='phase agent fixtures ')
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.root = Path(cls.temporary.name)
        cls.jar = cls.root / 'agent folder' / 'phase agent.jar'
        cls.build = build_phase_agent(cls.jar, JDK, ASM)
        cls.source = cls.root / 'fixture sources'
        cls.classes = cls.root / 'fixture classes'
        cls.classes.mkdir()
        paths = []
        for relative, source in SOURCES.items():
            path = cls.source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding='utf-8')
            paths.append(path)
        cls.environment = os.environ.copy()
        for name in ('JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS', 'JDK_JAVA_OPTIONS'):
            cls.environment.pop(name, None)
        result = subprocess.run([str(cls.javac), '-J-Xmx128m', '-source', '8', '-target', '8', '-encoding', 'UTF-8',
                                 '-d', str(cls.classes), *map(str, paths)], env=cls.environment,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
        if result.returncode:
            raise AssertionError(result.stderr.decode('utf-8', 'replace'))

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='event directory with spaces ', dir=self.root)
        self.addCleanup(temporary.cleanup)
        self.events = Path(temporary.name)

    def launch(self, *, mode='normal', properties=(), through_environment=False, main='FixtureMain', arguments=None):
        environment = self.environment.copy()
        agent = '-javaagent:' + self.jar.as_posix() + '=' + self.events.as_posix()
        command = [str(self.java), '-Xmx128m', *properties]
        if through_environment:
            environment['JAVA_TOOL_OPTIONS'] = '-Dfixture.preserved=yes "' + agent + '"'
        else:
            command.append(agent)
        command.extend(['-cp', str(self.classes), main, *(arguments if arguments is not None else [mode])])
        return subprocess.run(command, env=environment, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)

    def trace(self):
        files = list(self.events.glob('events-*.json'))
        self.assertEqual(len(files), 1)
        value = json.loads(files[0].read_text(encoding='utf-8'))
        self.assertEqual(value['schema_version'], 1)
        self.assertEqual(value['kind'], 'testrank-phase-events')
        self.assertGreater(value['pid'], 0)
        self.assertTrue(value['java_version'].startswith('1.8.'))
        self.assertGreater(value['max_heap_bytes'], 0)
        self.assertLessEqual(value['max_heap_bytes'], 128 * 1024 * 1024)
        self.assertEqual(files[0].name, 'events-' + str(value['pid']) + '.json')
        return value

    def test_build_contains_agent_asm_manifest_and_pinned_inputs(self):
        self.assertEqual(self.build['sha256'], sha(self.jar))
        self.assertEqual(self.build['asm']['sha256'], sha(ASM))
        self.assertTrue(self.build['source_sha256'])
        with zipfile.ZipFile(self.jar) as jar:
            self.assertIn('Premain-Class: testrank.phase.PhaseAgent', jar.read('META-INF/MANIFEST.MF').decode())
            self.assertIn('org/objectweb/asm/ClassReader.class', jar.namelist())
            self.assertIn('testrank/phase/PhaseTransformer.class', jar.namelist())
            self.assertEqual(int.from_bytes(jar.read('testrank/phase/PhaseAgent.class')[6:8], 'big'), 52)
        with self.assertRaises(FileExistsError):
            build_phase_agent(self.jar, JDK, ASM)

    def test_normal_nested_phases_and_bytecode_sources_are_unchanged(self):
        before = {path: sha(path) for path in [*self.source.rglob('*.java'), *self.classes.rglob('*.class')]}
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        trace = self.trace()
        self.assertEqual(trace['dropped_events'], 0)
        self.assertEqual(trace['instrumentation_errors'], [])
        self.assertEqual([event['phase'] for event in trace['events']], NORMAL_PHASES)
        self.assertEqual([event['sequence'] for event in trace['events']], list(range(1, 17)))
        self.assertEqual(len({event['invocation_id'] for event in trace['events']}), 1)
        self.assertEqual(len({event['thread_id'] for event in trace['events']}), 1)
        self.assertTrue(all(type(event['nano_time']) is int for event in trace['events']))
        self.assertEqual([event['nano_time'] for event in trace['events']], sorted(event['nano_time'] for event in trace['events']))
        self.assertEqual(len(trace['transformations']), 4)
        for item in trace['transformations']:
            source = self.classes / (item['classname'].replace('.', '/') + '.class')
            self.assertEqual(item['input_sha256'], sha(source))
            self.assertRegex(item['output_sha256'], r'^[0-9a-f]{64}$')
            self.assertNotEqual(item['input_sha256'], item['output_sha256'])
        self.assertEqual({path: sha(path) for path in before}, before)

    def test_each_test_invocation_has_a_distinct_context(self):
        result = self.launch(mode='twice')
        self.assertEqual(result.returncode, 0)
        events = self.trace()['events']
        self.assertEqual(len(events), 32)
        self.assertNotEqual(events[0]['invocation_id'], events[16]['invocation_id'])
        self.assertEqual(events[0]['method'], 'testAnswerBadRequestInsteadOfEndlessLoop')
        self.assertEqual(events[16]['method'], 'testAnswerFromFilterShouldBeServed')

    def test_http_exceptions_leave_the_true_phase_open_without_fake_returns(self):
        for name, last_phase in (('execute', 'http_execute_enter'), ('consume', 'http_consume_enter'),
                                 ('close', 'http_client_close_enter')):
            with self.subTest(failure=name):
                # A separate JVM and output directory for each failure branch.
                target = self.events / name
                target.mkdir()
                original = self.events
                self.events = target
                try:
                    result = self.launch(properties=['-Dfixture.' + name + '.fail=true'])
                    self.assertNotEqual(result.returncode, 0)
                    trace = self.trace()
                    phases = [event['phase'] for event in trace['events']]
                    self.assertEqual(phases[-1], last_phase)
                    self.assertNotIn('method_return', phases)
                    self.assertNotIn('http_exit', phases)
                    self.assertEqual(trace['instrumentation_errors'], [])
                finally:
                    self.events = original

    def test_hostname_exception_does_not_claim_proxy_start_returned(self):
        result = self.launch(properties=['-Dfixture.hostname.fail=true'])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual([event['phase'] for event in self.trace()['events']],
                         ['method_enter', 'proxy_start_enter', 'hostname_enter'])

    def test_no_target_class_creates_no_event_file(self):
        result = self.launch(mode='none')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(list(self.events.iterdir()), [])

    def test_helpers_after_real_method_return_do_not_inherit_old_context(self):
        result = self.launch(mode='after')
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        self.assertEqual([event['phase'] for event in self.trace()['events']], NORMAL_PHASES)

    def test_quoted_java_tool_options_propagates_with_spaces_without_probe_trace(self):
        result = self.launch(through_environment=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        self.assertIn(b'fixture done yes', result.stdout)
        self.assertEqual([event['phase'] for event in self.trace()['events']], NORMAL_PHASES)
        probe_events = self.events / 'version probe'
        probe_events.mkdir()
        environment = self.environment.copy()
        environment['JAVA_TOOL_OPTIONS'] = '"-javaagent:' + self.jar.as_posix() + '=' + probe_events.as_posix() + '"'
        probe = subprocess.run([str(self.java), '-Xmx128m', '-version'], env=environment,
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
        self.assertEqual(probe.returncode, 0)
        self.assertIn(b'Picked up JAVA_TOOL_OPTIONS', probe.stderr)
        self.assertEqual(list(probe_events.iterdir()), [])

    def test_child_first_fixture_loader_can_resolve_system_agent_helpers(self):
        result = self.launch(main='ChildLoaderMain', arguments=[str(self.classes)])
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        self.assertEqual([event['phase'] for event in self.trace()['events']], NORMAL_PHASES)

    def test_event_buffer_is_bounded_and_reports_drops(self):
        result = self.launch(properties=['-Dfixture.iterations=8000'])
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        trace = self.trace()
        self.assertEqual(len(trace['events']), 100000)
        self.assertEqual(trace['dropped_events'], 12002)
        self.assertEqual(trace['instrumentation_errors'], [])

    def test_target_signature_failure_is_visible_as_invalid_health(self):
        invalid = self.root / 'invalid target'
        invalid.mkdir()
        source = invalid / 'DirectRequestTest.java'
        source.write_text('package org.littleshoot.proxy; public class DirectRequestTest {'
                          ' public void testAnswerBadRequestInsteadOfEndlessLoop() {} }', encoding='utf-8')
        compiled = invalid / 'classes'
        compiled.mkdir()
        result = subprocess.run([str(self.javac), '-J-Xmx128m', '-d', str(compiled), str(source)],
                                env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        command = [str(self.java), '-Xmx128m', '-javaagent:' + self.jar.as_posix() + '=' + self.events.as_posix(),
                   '-cp', str(compiled) + os.pathsep + str(self.classes), 'FixtureMain', 'normal']
        subprocess.run(command, env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        trace = self.trace()
        self.assertTrue(trace['instrumentation_errors'])
        self.assertEqual(trace['events'], [])


if __name__ == '__main__':
    unittest.main()
