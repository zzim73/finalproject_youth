package com.youth.backend.thread;

import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.Node;
import org.w3c.dom.NodeList;
import org.w3c.dom.Text;

import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.transform.OutputKeys;
import javax.xml.transform.TransformerException;
import javax.xml.transform.TransformerFactory;
import javax.xml.transform.dom.DOMSource;
import javax.xml.transform.stream.StreamResult;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

/** 채우기 담당: HWPX의 빈자리에 값을 쓰거나 안내 글을 값으로 바꾼 새 파일을 만든다. 원본은 고치지 않고, DB와 AI는 모른다 */
final class HwpxFiller {
    private static final long MAX_BYTES = 50L * 1024 * 1024; // 압축을 풀면 아주 커지는 파일이 메모리를 다 쓰지 않게 한다
    private static final Pattern BLANK = Pattern.compile("\\s*", Pattern.UNICODE_CHARACTER_CLASS);
    private static final Pattern GAP = Pattern.compile("[\\s_]*", Pattern.UNICODE_CHARACTER_CLASS); // 줄 안의 빈자리는 밑줄로도 그린다
    private static final Pattern NOT_XML = Pattern.compile("[^\\t\\n\\x{20}-\\x{D7FF}\\x{E000}-\\x{FFFD}\\x{10000}-\\x{10FFFF}]");

    private HwpxFiller() {
    }

    /**
     * 쓸 곳과 값. paragraph는 그 구역의 모든 문단(p)을 문서 순서로 셌을 때의 번호(0부터).
     * start가 null이면 빈 표 칸, 아니면 "성명 :   (서명)"처럼 줄 안의 빈자리(start~end, 글자 단위).
     * was가 있으면 안내 글이 든 표 칸이다. paragraph는 그 칸의 첫 문단이고, 칸의 글이 was(SHA-256)와 같을 때만 모두 지우고 쓴다
     */
    record Write(int section, int paragraph, Integer start, Integer end, String value, String was) {
        Write(int section, int paragraph, Integer start, Integer end, String value) {
            this(section, paragraph, start, end, value, null);
        }
    }

    /** done은 실제로 쓴 것. 비어 있지 않거나 없는 자리는 쓰지 않고 뺀다 */
    record Filled(byte[] file, Set<Write> done) {
    }

    static Filled fill(Path hwpx, List<Write> writes) throws IOException {
        Set<Write> done = new HashSet<>();
        Map<ZipEntry, byte[]> files = new LinkedHashMap<>();
        try (var in = new ZipFile(hwpx.toFile())) {
            long left = MAX_BYTES;
            for (ZipEntry e : Collections.list(in.entries())) { // 순서를 그대로 둔다. mimetype이 맨 앞이어야 한다
                byte[] data;
                try (var stream = in.getInputStream(e)) {
                    data = stream.readNBytes((int) left + 1);
                }
                left -= data.length;
                if (left < 0) throw new IOException("파일이 너무 큼");
                files.put(e, data);
            }
        }
        ZipEntry head = files.keySet().stream().filter(e -> e.getName().equals("Contents/header.xml")).findFirst().orElse(null);
        Styles styles = head != null ? new Styles(parse(files.get(head))) : null;
        for (var file : files.entrySet()) {
            List<Write> here = writes.stream().filter(w -> file.getKey().getName().equals("Contents/section" + w.section + ".xml")).toList();
            if (!here.isEmpty() || styles != null && file.getKey().getName().matches("Contents/section\\d+\\.xml")) file.setValue(section(file.getValue(), here, styles, done));
        }
        if (styles != null && !styles.made.isEmpty()) files.put(head, bytes(styles.doc));

        var out = new ByteArrayOutputStream();
        try (var zip = new ZipOutputStream(out)) {
            for (var file : files.entrySet()) {
                zip.putNextEntry(entry(file.getKey(), file.getValue()));
                zip.write(file.getValue());
                zip.closeEntry();
            }
        }
        return new Filled(out.toByteArray(), done);
    }

    /** 글자 모양과 문단 모양 목록. 안내 글은 파란색이나 회색 기울임이라, 그대로 쓰면 초안도 같은 색이 된다 */
    private static final class Styles {
        final Document doc;
        final Map<String, String> made = new HashMap<>();

        Styles(Document doc) {
            this.doc = doc;
        }

        /** 색과 기울임만 뺀 모양을 목록에 더하고 그 번호를 준다. 모르는 모양이면 null */
        String plain(String id) {
            if (made.containsKey(id)) return made.get(id);
            NodeList found = doc.getElementsByTagNameNS("*", "charPr");
            Element from = null;
            int last = -1;
            for (int i = 0; i < found.getLength(); i++) {
                Element c = (Element) found.item(i);
                if (c.getAttribute("id").equals(id)) from = c;
                if (c.getAttribute("id").matches("\\d{1,9}")) last = Math.max(last, Integer.parseInt(c.getAttribute("id")));
            }
            if (from == null) return null;
            List<Element> italic = children(from, "italic");
            if (italic.isEmpty() && Set.of("", "#000000", "none").contains(from.getAttribute("textColor"))) return id;
            Element box = (Element) from.getParentNode(), copy = (Element) from.cloneNode(true);
            children(copy, "italic").forEach(copy::removeChild);
            copy.setAttribute("id", String.valueOf(last + 1));
            copy.setAttribute("textColor", "#000000");
            box.appendChild(copy);
            if (box.hasAttribute("itemCnt")) box.setAttribute("itemCnt", String.valueOf(children(box, "charPr").size()));
            made.put(id, String.valueOf(last + 1));
            return made.get(id);
        }

        /** 줄 간격이 글자보다 좁게 고정된 문단 모양이면 간격만 넓힌 모양을 목록에 더하고 그 번호를 준다. 그대로 쓰면 여러 줄이 겹친다 */
        String loose(String id, String letter) {
            if (made.containsKey("p" + id)) return made.get("p" + id);
            Element from = find("paraPr", id), c = find("charPr", letter);
            if (from == null || c == null || !(from.getElementsByTagNameNS("*", "lineSpacing").item(0) instanceof Element gap)) return id;
            if (!"FIXED".equals(gap.getAttribute("type")) || number(gap, "value") >= number(c, "height")) return id;
            Element box = (Element) from.getParentNode(), copy = (Element) from.cloneNode(true);
            int last = children(box, "paraPr").stream().mapToInt(x -> number(x, "id")).max().orElse(0);
            NodeList gaps = copy.getElementsByTagNameNS("*", "lineSpacing"); // 한글 버전에 따라 골라 읽는 값이 둘 들어 있다
            for (int i = 0; i < gaps.getLength(); i++) {
                ((Element) gaps.item(i)).setAttribute("type", "PERCENT");
                ((Element) gaps.item(i)).setAttribute("value", "160"); // 한글의 기본 줄 간격
            }
            copy.setAttribute("id", String.valueOf(last + 1));
            box.appendChild(copy);
            if (box.hasAttribute("itemCnt")) box.setAttribute("itemCnt", String.valueOf(children(box, "paraPr").size()));
            made.put("p" + id, String.valueOf(last + 1));
            return made.get("p" + id);
        }

        private Element find(String name, String id) {
            NodeList found = doc.getElementsByTagNameNS("*", name);
            for (int i = 0; i < found.getLength(); i++) if (found.item(i) instanceof Element e && e.getAttribute("id").equals(id)) return e;
            return null;
        }

        private static int number(Element e, String name) {
            return e.getAttribute(name).matches("\\d{1,9}") ? Integer.parseInt(e.getAttribute(name)) : 0;
        }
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

    private static Document parse(byte[] xml) throws IOException {
        try {
            var factory = DocumentBuilderFactory.newInstance();
            factory.setNamespaceAware(true);
            factory.setCoalescing(true);
            // 사용자가 올린 파일이다. 바깥 파일을 읽게 하는 XML을 막는다
            factory.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
            factory.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
            return factory.newDocumentBuilder().parse(new ByteArrayInputStream(xml));
        } catch (IOException e) {
            throw e;
        } catch (Exception e) {
            throw new IOException("양식의 XML을 읽지 못함", e);
        }
    }

    private static byte[] bytes(Document doc) throws IOException {
        try {
            var writer = TransformerFactory.newInstance().newTransformer();
            if (doc.getXmlStandalone()) writer.setOutputProperty(OutputKeys.STANDALONE, "yes"); // 원본의 첫 줄과 같게
            var out = new ByteArrayOutputStream();
            writer.transform(new DOMSource(doc), new StreamResult(out));
            return out.toByteArray();
        } catch (TransformerException e) {
            throw new IOException("양식의 XML을 고치지 못함", e);
        }
    }

    private static byte[] section(byte[] xml, List<Write> writes, Styles styles, Set<Write> done) throws IOException {
        Document doc = parse(xml);
        List<Element> paragraphs = all(doc.getDocumentElement()); // 먼저 모두 세어 둬서, 쓰는 동안 문단이 줄어도 번호가 밀리지 않는다
        // 한 줄에 빈자리가 여럿이면 뒤에서부터 써야 앞의 자리가 밀리지 않는다
        writes.stream().sorted(Comparator.comparing((Write w) -> w.start == null ? 0 : w.start).reversed()).forEach(w -> {
            if (w.paragraph < 0 || w.paragraph >= paragraphs.size()) return;
            Element p = paragraphs.get(w.paragraph);
            String value = NOT_XML.matcher(w.value.replace("\r\n", "\n").replace('\r', '\n')).replaceAll("").replace('\t', ' ').strip();
            if (value.isEmpty()) return;
            boolean ok = w.was != null ? guide(p, w.was, value, styles) : w.start == null ? cell(p, value) : gap(p, w.start, w.end, value.replaceAll("\\s*\\n\\s*", " "));
            if (!ok) return;
            if (w.start == null && styles != null && p.hasAttribute("paraPrIDRef"))
                p.setAttribute("paraPrIDRef", styles.loose(p.getAttribute("paraPrIDRef"), children(p, "run").getFirst().getAttribute("charPrIDRef")));
            children(p, "linesegarray").forEach(p::removeChild); // 줄 배치를 지우면 한글이 열 때 다시 계산한다
            done.add(w);
        });
        boolean loosened = false;
        if (styles != null) for (Element p : paragraphs) loosened |= loosen(p, styles);
        return loosened || writes.stream().anyMatch(done::contains) ? bytes(doc) : xml;
    }

    /** 우리가 쓰지 않은 문단도 줄 간격이 글자보다 좁게 고정된 채 두 줄이 넘으면 넓힌다. 한글이 줄을 다시 놓을 때 양식의 안내 글끼리 겹친다 */
    private static boolean loosen(Element p, Styles styles) {
        List<Element> lines = children(p, "linesegarray");
        if (lines.stream().mapToInt(x -> children(x, "lineseg").size()).sum() < 2) return false;
        Element run = children(p, "run").stream().filter(r -> children(r, "t").stream().anyMatch(t -> !blank(t.getTextContent()))).findFirst().orElse(null);
        if (run == null) return false;
        String id = p.getAttribute("paraPrIDRef"), loose = styles.loose(id, run.getAttribute("charPrIDRef"));
        if (loose.equals(id)) return false;
        p.setAttribute("paraPrIDRef", loose);
        lines.forEach(p::removeChild);
        return true;
    }

    /** 안내 글이 든 표 칸. 원래 글이 그대로일 때만 모두 지우고 쓴다. 남는 빈 문단도 지워서 아래에 빈 줄이 생기지 않게 한다 */
    private static boolean guide(Element first, String was, String value, Styles styles) {
        Element box = (Element) first.getParentNode();
        List<Element> ps = children(box, "p");
        if (styles == null || !"tc".equals(box.getParentNode().getLocalName()) || ps.getFirst() != first) return false;
        for (String no : List.of("tbl", "pic")) if (box.getElementsByTagNameNS("*", no).getLength() > 0) return false;
        if (!was.equals(sha(String.join("\n", ps.stream().map(p -> own(texts(p))).toList())))) return false;
        Element run = ps.stream().flatMap(p -> children(p, "run").stream()).filter(r -> children(r, "t").stream().anyMatch(t -> !blank(t.getTextContent()))).findFirst().orElse(null);
        List<Element> runs = children(first, "run");
        String style = run == null || runs.isEmpty() ? null : styles.plain(run.getAttribute("charPrIDRef"));
        if (style == null) return false;
        for (Element p : ps) {
            for (Element t : texts(p)) t.getParentNode().removeChild(t);
            // 책갈피처럼 글자가 아닌 것이 든 문단은 남긴다
            if (p != first && children(p, "run").stream().noneMatch(r -> r.getElementsByTagName("*").getLength() > 0)) box.removeChild(p);
        }
        runs.getFirst().setAttribute("charPrIDRef", style);
        return cell(first, value);
    }

    private static String sha(String s) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(s.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) { // 모든 Java에 있다
            throw new IllegalStateException(e);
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

    /** 줄 안의 빈자리. 띄어쓰기와 밑줄만 바꾸고 다른 글자와 표시는 그대로 둔다 */
    private static boolean gap(Element p, int from, Integer to, String value) {
        String own = own(texts(p));
        int count = own.codePointCount(0, own.length());
        if (to == null || from < 0 || from > to || to > count) return false;
        int start = own.offsetByCodePoints(0, from), end = own.offsetByCodePoints(0, to); // Python은 이모지도 한 글자로 센다
        if (!GAP.matcher(own.substring(start, end)).matches()) return false;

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
