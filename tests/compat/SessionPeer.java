import io.netty.buffer.ByteBuf;
import io.netty.buffer.Unpooled;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Random;
import javax.crypto.Cipher;
import net.minecraft.network.protocol.login.ClientboundKeyPacket;
import net.minecraft.network.protocol.login.ServerboundKeyPacket;
import net.minecraft.util.crypto.PublicPeerInfo;
import net.minecraft.util.crypto.SessionKeyExchange;
import net.minecraft.util.crypto.SessionKeys;
import net.minecraft.util.crypto.StreamCryptoUtils;

/** Exercise the supplied game's peer, codecs, digest and stream ciphers on a private pipe. */
public final class SessionPeer {
    static void require(boolean ok, String what) {
        if (!ok) throw new AssertionError(what);
    }
    static void exchange(String exe, String name, int trial) throws Exception {
        Process nativePeer = new ProcessBuilder(exe,name).redirectError(ProcessBuilder.Redirect.INHERIT).start();
        try (DataInputStream in=new DataInputStream(nativePeer.getInputStream());
             DataOutputStream out=new DataOutputStream(nativePeer.getOutputStream())) {
            byte[] hello = new byte[in.readUnsignedShort()];
            in.readFully(hello);
            ByteBuf frame = Unpooled.wrappedBuffer(hello);
            var packet=ClientboundKeyPacket.STREAM_CODEC.decode(frame);
            require(!frame.isReadable() && packet.shouldAuthenticate() && packet.serverId().equals("server"),"greeting");
            var peer=SessionKeyExchange.createClientSide(name,779,packet.salt(),true);
            SessionKeys keys=peer.createSessionKeys(new PublicPeerInfo(packet.serverKey(),packet.serverId()));
            byte[] tag=keys.computeIntegrityDigest();
            ByteBuf reply=Unpooled.buffer();
            ServerboundKeyPacket.STREAM_CODEC.encode(reply,new ServerboundKeyPacket(peer.publicKey(),tag));
            byte[] bytes=new byte[reply.readableBytes()];
            reply.readBytes(bytes);
            if (trial==0) System.out.println("Official key frame sizes "+hello.length+" / "+bytes.length);
            out.writeShort(bytes.length);
            out.write(bytes);
            out.write(keys.computeKeysAuthenticationDigest().getBytes(StandardCharsets.US_ASCII));
            out.flush();
            require(in.readUnsignedByte()==1,"session verification");
            var pair=new StreamCryptoUtils.IVGenerator(tag).generatePair();
            var client=SessionKeyExchange.DEFAULT_CLIENT_SIDE;
            var encrypt=StreamCryptoUtils.getCipher(Cipher.ENCRYPT_MODE,keys.outboundStreamKey(client),pair.clientToServer());
            var decrypt=StreamCryptoUtils.getCipher(Cipher.DECRYPT_MODE,keys.inboundStreamKey(client),pair.serverToClient());
            var input=new Random(trial);
            for (int n : new int[]{1,2,7,15,16,17,252,512,4097,8192}) {
                byte[] plain=new byte[n];
                input.nextBytes(plain);
                out.writeShort(n);
                out.write(encrypt.update(plain));
                out.flush();
                byte[] response=new byte[n];
                in.readFully(response);
                for (int i=0;i<n;i++) plain[i]^=(byte)(i+23);
                require(Arrays.equals(plain,decrypt.update(response)),"fragmented stream "+n);
            }
            out.writeShort(0);
            out.flush();
            require(nativePeer.waitFor()==0,"native peer");
        } finally {
            if (nativePeer.isAlive()) nativePeer.destroyForcibly().waitFor();
        }
    }
    public static void main(String[] args) throws Exception {
        for (int i=0;i<12;i++)
            exchange(args[0],i%2==0 ? "LoginPeer_"+i : "LongIdentity_123",i);
        System.out.println("12 Java handshakes and 120 bidirectional stream observations passed");
    }
}
