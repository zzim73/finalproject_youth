package com.youth.backend.thread;

import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.Node;
import org.w3c.dom.NodeList;
import org.w3c.dom.Text;

import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.transform.OutputKeys;
import javax.xml.transform.TransformerFactory;
import javax.xml.transform.dom.DOMSource;
import javax.xml.transform.stream.StreamResult;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

/** 채우기 담당: HWPX의 빈자리에 값을 써넣은 새 파일을 만든다. 원본은 고치지 않고, DB와 AI는 모른다 */
final class HwpxFiller {
    private static final long MAX_BYTES = 50L * 1024 * 1024; // 압축을 풀면 아주 커지는 파일이 메모리를 다 쓰지 않게 한다
    private static final Pattern BLANK = Pattern.compile("\\s*", Pattern.UNICODE_CHARACTER_CLASS);
    private static final Pattern NOT_XML = Pattern.compile("[^\\t\\n\\x{20}-\\x{D7FF}\\x{E000}-\\x{FFFD}\\x{10000}-\\x{10FFFF}]");

    private HwpxFiller() {
    }

    /**
     * 쓸 곳과 값. paragraph는 그 구역의 모든 문단(p)을 문서 순서로 셌을 때의 번호(0부터).
     * start가 null이면 빈 표 칸, 아니면 "성명 :   (서명)"처럼 줄 안의 빈자리(start~end, 글자 단위)
     */
    record Write(int section, int paragraph, Integer start, Integer end, String value) {
    }

    /** done은 실제로 쓴 것. 비어 있지 않거나 없는 자리는 쓰지 않고 뺀다 */
    record Filled(byte[] file, Set<Write> done) {
    }

    static Filled fill(Path hwpx, List<Write> writes) throws IOException {
        Set<Write> done = new HashSet<>();
        var out = new ByteArrayOutputStream();
        try (var in = new ZipFile(hwpx.toFile()); var zip = new ZipOutputStream(out)) {
            long left = MAX_BYTES;
            for (ZipEntry e : Collections.list(in.entries())) { // 순서를 그대로 둔다. mimetype이 맨 앞이어야 한다
                byte[] data;
                try (var stream = in.getInputStream(e)) {
                    data = stream.readNBytes((int) left + 1);
                }
                left -= data.length;
                if (left < 0) throw new IOException("파일이 너무 큼");
                List<Write> here = writes.stream().filter(w -> e.getName().equals("Contents/section" + w.section + ".xml")).toList();
                if (!here.isEmpty()) data = section(data, here, done);
                zip.putNextEntry(entry(e, data));
                zip.write(data);
                zip.closeEntry();
            }
        }
        return new Filled(out.toByteArray(), done);
    }

    /** mimetype은 압축하지 않는 것이 규격이다. 변환 도구가 만든 파일은 압축돼 있어서 여기서 맞춘다 */
    private static ZipEntry entry(ZipEntry from, byte[] data) {
        var e = new ZipEntry(from.getName());
        if (from.getMethod() == ZipEntry.STORED || from.getName().equals("mimetype")) {
            var crc = new CRC32();
            crc.update(data);
            e.setMethod(ZipEntry.STORED);
            e.setSize(data.length);
            e.setCrc(crc.getValue());
        }
        return e;
    }

    private static byte[] section(byte[] xml, List<Write> writes, Set<Write> done) throws IOException {
        try {
            var factory = DocumentBuilderFactory.newInstance();
            factory.setNamespaceAware(true);
            factory.setCoalescing(true);
            // 사용자가 올린 파일이다. 바깥 파일을 읽게 하는 XML을 막는다
            factory.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
            factory.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
            Document doc = factory.newDocumentBuilder().parse(new ByteArrayInputStream(xml));
            List<Element> paragraphs = all(doc.getDocumentElement());
            // 한 줄에 빈자리가 여럿이면 뒤에서부터 써야 앞의 자리가 밀리지 않는다
            writes.stream().sorted(Comparator.comparing((Write w) -> w.start == null ? 0 : w.start).reversed()).forEach(w -> {
                if (w.paragraph < 0 || w.paragraph >= paragraphs.size()) return;
                Element p = paragraphs.get(w.paragraph);
                String value = NOT_XML.matcher(w.value.replace("\r\n", "\n").replace('\r', '\n')).replaceAll("").replace('\t', ' ').strip();
                if (value.isEmpty() || !(w.start == null ? cell(p, value) : gap(p, w.start, w.end, value.replaceAll("\\s*\\n\\s*", " ")))) return;
                children(p, "linesegarray").forEach(p::removeChild); // 줄 배치를 지우면 한글이 열 때 다시 계산한다
                done.add(w);
            });
            var writer = TransformerFactory.newInstance().newTransformer();
            if (doc.getXmlStandalone()) writer.setOutputProperty(OutputKeys.STANDALONE, "yes"); // 원본의 첫 줄과 같게
            var out = new ByteArrayOutputStream();
            writer.transform(new DOMSource(doc), new StreamResult(out));
            return out.toByteArray();
        } catch (IOException e) {
            throw e;
        } catch (Exception e) {
            throw new IOException("양식의 XML을 고치지 못함", e);
        }
    }

    /** 빈 표 칸. 첫 글자 묶음에 써서 양식의 글꼴을 따른다 */
    private static boolean cell(Element p, String value) {
        List<Element> runs = children(p, "run"), texts = texts(p);
        if (runs.isEmpty() || !blank(own(texts)) || p.getElementsByTagNameNS("*", "tbl").getLength() > 0) return false;
        for (Element t : texts) while (t.hasChildNodes()) t.removeChild(t.getFirstChild());
        Element run = runs.getFirst(), t = texts.isEmpty() ? (Element) run.appendChild(same(run, "t")) : texts.getFirst();
        String[] lines = value.split("\n", -1);
        for (int i = 0; i < lines.length; i++) {
            if (i > 0) t.appendChild(same(run, "lineBreak"));
            if (!lines[i].isEmpty()) t.appendChild(p.getOwnerDocument().createTextNode(lines[i]));
        }
        return true;
    }

    /** 줄 안의 빈자리. 띄어쓰기만 바꾸고 다른 글자와 표시는 그대로 둔다 */
    private static boolean gap(Element p, int from, Integer to, String value) {
        String own = own(texts(p));
        int count = own.codePointCount(0, own.length());
        if (to == null || from < 0 || from > to || to > count) return false;
        int start = own.offsetByCodePoints(0, from), end = own.offsetByCodePoints(0, to); // Python은 이모지도 한 글자로 센다
        if (!blank(own.substring(start, end))) return false;

        List<Text> parts = new ArrayList<>();
        for (Element t : texts(p))
            for (Node n = t.getFirstChild(); n != null; n = n.getNextSibling()) {
                if (n instanceof Text text) parts.add(text);
                else if (n.hasChildNodes()) return false; // 모르는 표시가 섞인 줄
            }
        // 뒤에 (서명) 같은 글자가 있으면 원래 자리에서 밀리지 않게 남은 칸을 띄운다
        String put = " " + value + (end == own.length() ? "" : " ".repeat(Math.max(2, width(own.substring(start, end)) - width(value) - 1)));
        int at = 0;
        boolean done = false;
        for (int i = 0; i < parts.size(); i++) {
            String s = parts.get(i).getData();
            int a = at;
            at += s.length();
            if (!done && start <= at && (start < at || start == end || i == parts.size() - 1)) {
                parts.get(i).setData(s.substring(0, start - a) + put + s.substring(Math.max(start, Math.min(end, at)) - a));
                done = true;
            } else if (done && a < end) {
                parts.get(i).setData(s.substring(Math.min(end, at) - a));
            }
        }
        return done;
    }

    private static List<Element> all(Element root) {
        List<Element> out = new ArrayList<>();
        NodeList found = root.getElementsByTagNameNS("*", "p");
        for (int i = 0; i < found.getLength(); i++) out.add((Element) found.item(i));
        return out;
    }

    private static List<Element> children(Element of, String name) {
        List<Element> out = new ArrayList<>();
        for (Node n = of.getFirstChild(); n != null; n = n.getNextSibling())
            if (n instanceof Element e && name.equals(e.getLocalName())) out.add(e);
        return out;
    }

    /** 이 문단에 바로 적힌 글자 묶음. 문단 안에 든 표의 글자는 뺀다 */
    private static List<Element> texts(Element p) {
        return children(p, "run").stream().flatMap(r -> children(r, "t").stream()).toList();
    }

    private static String own(List<Element> texts) {
        return String.join("", texts.stream().map(Element::getTextContent).toList());
    }

    private static Element same(Element run, String name) {
        return run.getOwnerDocument().createElementNS(run.getNamespaceURI(), run.getPrefix() == null ? name : run.getPrefix() + ":" + name);
    }

    private static boolean blank(String s) {
        return BLANK.matcher(s).matches();
    }

    /** 화면에서 차지하는 폭. 한글은 2칸으로 어림한다 */
    private static int width(String s) {
        return s.codePoints().map(c -> c >= 0x1100 ? 2 : 1).sum();
    }
}
