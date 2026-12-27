// Пакетные запросы к проекту fm.exe в Ghidra (headless).
// Аргументы: <файл запросов> <файл результата>. Одна строка — один запрос:
//   decompile <addr>            — псевдо-C функции, содержащей адрес
//   strings <текст>             — строки (ascii и utf16), содержащие текст, и функции, которые на них ссылаются
//   vtable <ClassName>          — vftable класса по RTTI и функции в ней
//   callers <addr>              — кто вызывает функцию по адресу
//   xrefs <addr>                — все ссылки на адрес
//@category FM2007
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import ghidra.program.model.symbol.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public class FmQuery extends GhidraScript {
    private PrintWriter out;
    private DecompInterface dec;

    @Override
    protected void run() throws Exception {
        String[] a = getScriptArgs();
        List<String> qs = Files.readAllLines(Paths.get(a[0]), StandardCharsets.UTF_8);
        out = new PrintWriter(new OutputStreamWriter(new FileOutputStream(a[1]), StandardCharsets.UTF_8));
        dec = new DecompInterface();
        dec.openProgram(currentProgram);
        for (String q : qs) {
            q = q.trim();
            if (q.isEmpty() || q.startsWith("#")) continue;
            out.println("### " + q);
            try {
                String[] p = q.split("\\s+", 2);
                switch (p[0]) {
                    case "decompile": decompile(toAddr(p[1])); break;
                    case "strings": strings(p[1]); break;
                    case "vtable": vtable(p[1]); break;
                    case "callers": callers(toAddr(p[1])); break;
                    case "xrefs": xrefs(toAddr(p[1])); break;
                    case "disasm": disasm(toAddr(Long.decode(p[1]))); break;
                    case "rawf": { String[] r = p[1].trim().split("\\s+"); Address a0 = toAddr(Long.decode(r[0])); disassemble(a0); raw(a0, r.length > 1 ? Integer.parseInt(r[1]) : 60); } break;   // 15.12: принудительно дизассемблировать
                    case "raw": { String[] r = p[1].trim().split("\\s+"); raw(toAddr(Long.decode(r[0])), r.length > 1 ? Integer.parseInt(r[1]) : 60); } break;
                    case "const": constUses(Long.decode(p[1])); break;
                    default: out.println("unknown query");
                }
            } catch (Exception e) {
                out.println("ERROR " + e);
            }
            out.println();
            out.flush();
        }
        out.close();
    }

    private String fname(Address x) {
        Function f = getFunctionContaining(x);
        return f == null ? "(no function)" : f.getName() + "@" + f.getEntryPoint();
    }

    private void decompile(Address x) {
        Function f = getFunctionContaining(x);
        if (f == null) {                       // методы без ссылок (только из vtable) Ghidra не распознаёт
            disassemble(x);
            f = createFunction(x, null);
            if (f == null) { out.println("no function at " + x); return; }
            out.println("// created function at " + x);
        }
        DecompileResults r = dec.decompileFunction(f, 120, monitor);
        out.println("// " + f.getName() + " @ " + f.getEntryPoint() + " size " + f.getBody().getNumAddresses());
        out.println(r.decompileCompleted() ? r.getDecompiledFunction().getC() : "decompile failed: " + r.getErrorMessage());
    }

    private List<Address> findAll(byte[] pat, int limit) throws Exception {
        List<Address> res = new ArrayList<>();
        Memory m = currentProgram.getMemory();
        for (MemoryBlock b : m.getBlocks()) {
            if (!b.isInitialized()) continue;
            Address s = b.getStart();
            while (res.size() < limit) {
                Address h = m.findBytes(s, b.getEnd(), pat, null, true, monitor);
                if (h == null) break;
                res.add(h);
                s = h.add(1);
            }
        }
        return res;
    }

    private void strings(String text) throws Exception {
        byte[][] pats = { text.getBytes(StandardCharsets.US_ASCII), text.getBytes(StandardCharsets.UTF_16LE) };
        String[] kinds = { "ascii", "utf16" };
        for (int k = 0; k < 2; k++) {
            for (Address h : findAll(pats[k], 40)) {
                // начало строки: идём назад до нуля
                Address st = h;
                try {
                    int step = k == 0 ? 1 : 2;
                    while (true) {
                        Address prev = st.subtract(step);
                        byte b0 = getByte(prev);
                        byte b1 = k == 1 ? getByte(prev.add(1)) : 0;
                        if (b0 == 0 && b1 == 0) break;
                        if (k == 0 && b0 == 0) break;
                        st = prev;
                    }
                } catch (Exception e) { }
                Reference[] refs = getReferencesTo(st);
                out.println(kinds[k] + " " + st + " refs=" + refs.length);
                for (Reference r : refs) out.println("    from " + r.getFromAddress() + " in " + fname(r.getFromAddress()));
            }
        }
    }

    private void vtable(String cls) throws Exception {
        String mangled = ".?AV" + cls + "@@";
        List<Address> tds = findAll((mangled + "\0").getBytes(StandardCharsets.US_ASCII), 4);
        for (Address nameAddr : tds) {
            Address td = nameAddr.subtract(8);
            out.println("TypeDescriptor " + td);
            byte[] tdBytes = intLE((int) td.getOffset());
            for (Address colField : findAll(tdBytes, 50)) {
                Address col = colField.subtract(12);
                if (getInt(col) != 0) continue;
                int off = getInt(col.add(4));
                for (Address colRef : findAll(intLE((int) col.getOffset()), 10)) {
                    Address vt = colRef.add(4);
                    out.println("  COL " + col + " offset " + off + " -> vftable " + vt);
                    MemoryBlock text = currentProgram.getMemory().getBlock(".text");
                    for (int i = 0; i < 300; i++) {
                        if (i > 0 && getReferencesTo(vt.add(i * 4)).length > 0) break;   // началась следующая таблица
                        int fp = getInt(vt.add(i * 4));
                        Address fa = toAddr(Integer.toUnsignedLong(fp));
                        if (text == null || !text.contains(fa)) break;
                        Function f = getFunctionAt(fa);
                        if (f == null) {
                            disassemble(fa);
                            f = createFunction(fa, null);
                        }
                        out.println(String.format("    [%3d] +0x%03x %s", i, i * 4,
                            (f != null ? f.getName() : "?") + "@" + fa));
                    }
                }
            }
        }
    }

    private byte[] intLE(int v) {
        return new byte[] { (byte) v, (byte) (v >> 8), (byte) (v >> 16), (byte) (v >> 24) };
    }

    private void callers(Address x) {
        Function f = getFunctionContaining(x);
        Address e = f != null ? f.getEntryPoint() : x;
        Set<String> seen = new TreeSet<>();
        for (Reference r : getReferencesTo(e))
            seen.add(r.getReferenceType() + " from " + r.getFromAddress() + " in " + fname(r.getFromAddress()));
        for (String s : seen) out.println(s);
    }

    private void constUses(long value) {
        Listing l = currentProgram.getListing();
        int n = 0;
        Set<String> funcs = new TreeSet<>();
        for (Instruction ins : l.getInstructions(true)) {
            for (int i = 0; i < ins.getNumOperands(); i++) {
                for (Object o : ins.getOpObjects(i)) {
                    if (o instanceof ghidra.program.model.scalar.Scalar &&
                        ((ghidra.program.model.scalar.Scalar) o).getUnsignedValue() == value) {
                        funcs.add(fname(ins.getAddress()) + "  at " + ins.getAddress() + "  " + ins);
                        n++;
                    }
                }
            }
            if (n > 200) break;
        }
        for (String s : funcs) out.println(s);
    }

    private void disasm(Address x) {
        Function f = getFunctionContaining(x);
        if (f == null) { out.println("no function"); return; }
        Listing l = currentProgram.getListing();
        for (Instruction ins : l.getInstructions(f.getBody(), true))
            out.println(ins.getAddress() + "  " + ins);
    }

    private void raw(Address x, int n) {
        Listing l = currentProgram.getListing();
        Instruction ins = l.getInstructionAt(x);
        if (ins == null) { disassemble(x); ins = l.getInstructionAt(x); }
        if (ins == null) { out.println("cannot disassemble " + x); return; }
        for (int i = 0; i < n && ins != null; i++, ins = ins.getNext())
            out.println(ins.getAddress() + "  " + ins);
    }

    private void xrefs(Address x) {
        for (Reference r : getReferencesTo(x))
            out.println(r.getReferenceType() + " from " + r.getFromAddress() + " in " + fname(r.getFromAddress()));
    }
}
