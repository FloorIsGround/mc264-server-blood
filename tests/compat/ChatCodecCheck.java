import io.netty.buffer.ByteBuf;
import io.netty.buffer.Unpooled;
import java.nio.charset.StandardCharsets;
import java.security.KeyFactory;
import java.security.PublicKey;
import java.security.spec.X509EncodedKeySpec;
import java.time.Instant;
import java.util.BitSet;
import java.util.HexFormat;
import java.util.List;
import java.util.UUID;
import net.minecraft.commands.arguments.ArgumentSignatures;
import net.minecraft.network.chat.LastSeenMessages;
import net.minecraft.network.chat.MessageSignature;
import net.minecraft.network.chat.RemoteChatSession;
import net.minecraft.network.chat.SignedMessageBody;
import net.minecraft.network.protocol.game.ClientboundDeleteChatPacket;
import net.minecraft.network.protocol.game.ServerboundChatCommandSignedPacket;
import net.minecraft.network.protocol.game.ServerboundChatSessionUpdatePacket;
import net.minecraft.world.entity.player.ProfilePublicKey;

/**
 * Standalone protocol-779 chat codec oracle. Prints the exact Java 26.4.1
 * StreamCodec bytes for fixed vectors embedded in xb_proto tests.
 */
public final class ChatCodecCheck {
    private static final HexFormat HEX = HexFormat.of();

    private static final String KEY1_DER_HEX =
        "30820122300d06092a864886f70d01010105000382010f003082010a0282010100abeda591a8088f0019f5d6d00b66baae0962f5d691518f72edcc63289c6aa373bb53c2c536a4019a5551cd1e8e7465f507fc1fff79605549ab9b3e347d8f696c58e6a391ef33c3a94c1c0ce5c4f4f0979be60b629b5ab7dac9d26fa80a8f4fb460baf423d2c21032662ea8c60c9cd031fda65f0ad14e4868dc3c426cdc639bee01351d7ad8b107f45450cac201a48dca0c02454400912a02c2920b32f7a26d61e635ef8afae1bcf6c8a2270c6f465f0c2f7d6bd45155eca9e2fa6cf47cecf154cf79be1225e4b8f530be3ef41fc0c62019f8d34eab98a6fecfbf4329e0de99ad8197032cd743620078fbcb2d06159ce23449b6c080dd0b056ae03c7c7e4d0e830203010001";

    private static byte[] pattern256() {
        byte[] out = new byte[256];
        for (int i = 0; i < 256; i++) out[i] = (byte) i;
        return out;
    }

    private static <T> String encode(net.minecraft.network.codec.StreamCodec<ByteBuf, T> codec, T value) {
        ByteBuf buf = Unpooled.buffer();
        codec.encode(buf, value);
        byte[] raw = new byte[buf.readableBytes()];
        buf.readBytes(raw);
        return HEX.formatHex(raw);
    }

    public static void main(String[] args) throws Exception {
        UUID sender = new UUID(0x0102030405060708L, 0x090a0b0c0d0e0f10L);
        UUID session = new UUID(0x1112131415161718L, 0x191a1b1c1d1e1f20L);
        byte[] keyDer = HexFormat.of().parseHex(KEY1_DER_HEX);
        PublicKey key = KeyFactory.getInstance("RSA").generatePublic(new X509EncodedKeySpec(keyDer));
        ProfilePublicKey.Data profile = new ProfilePublicKey.Data(
            Instant.ofEpochMilli(1734900000123L), key, new byte[]{(byte) 0xde, (byte) 0xad, (byte) 0xbe, (byte) 0xef});
        RemoteChatSession.Data remote = new RemoteChatSession.Data(session, profile);

        System.out.println("PROFILE_PUBLIC_KEY_DATA=" + encode(ProfilePublicKey.Data.STREAM_CODEC, profile));
        System.out.println("REMOTE_CHAT_SESSION_DATA=" + encode(RemoteChatSession.Data.STREAM_CODEC, remote));
        System.out.println("SB_CHAT_SESSION_UPDATE=" +
            encode(ServerboundChatSessionUpdatePacket.STREAM_CODEC, new ServerboundChatSessionUpdatePacket(remote)));

        byte[] sigBytes = pattern256();
        System.out.println("MESSAGE_SIGNATURE=" + encode(MessageSignature.STREAM_CODEC, new MessageSignature(sigBytes)));
        System.out.println("MESSAGE_SIGNATURE_PACKED_FULL=" +
            encode(MessageSignature.Packed.STREAM_CODEC, new MessageSignature.Packed(new MessageSignature(sigBytes))));
        System.out.println("MESSAGE_SIGNATURE_PACKED_ID5=" +
            encode(MessageSignature.Packed.STREAM_CODEC, new MessageSignature.Packed(5)));

        BitSet ack = new BitSet();
        ack.set(0);
        ack.set(1);
        ack.set(5);
        LastSeenMessages.Update update = new LastSeenMessages.Update(3, ack, (byte) 7);
        System.out.println("LAST_SEEN_UPDATE=" + encode(LastSeenMessages.Update.STREAM_CODEC, update));

        LastSeenMessages.Packed packed = new LastSeenMessages.Packed(List.of(
            new MessageSignature.Packed(5),
            new MessageSignature.Packed(new MessageSignature(sigBytes))));
        System.out.println("LAST_SEEN_PACKED=" + encode(LastSeenMessages.Packed.STREAM_CODEC, packed));
        System.out.println("LAST_SEEN_PACKED_EMPTY=" +
            encode(LastSeenMessages.Packed.STREAM_CODEC, LastSeenMessages.Packed.EMPTY));

        ArgumentSignatures argSigs = new ArgumentSignatures(List.of(
            new ArgumentSignatures.Entry("target", new MessageSignature(sigBytes))));
        System.out.println("ARGUMENT_SIGNATURES=" +
            encode(ArgumentSignatures.STREAM_CODEC, argSigs));
        System.out.println("ARGUMENT_SIGNATURES_EMPTY=" +
            encode(ArgumentSignatures.STREAM_CODEC, ArgumentSignatures.EMPTY));

        ServerboundChatCommandSignedPacket cmd = new ServerboundChatCommandSignedPacket(
            "say hi", Instant.ofEpochMilli(1734900000123L), -1234567890123L, argSigs, update);
        System.out.println("SB_CHAT_COMMAND_SIGNED=" +
            encode(ServerboundChatCommandSignedPacket.STREAM_CODEC, cmd));

        SignedMessageBody.Packed body = new SignedMessageBody.Packed(
            "hello signed", Instant.ofEpochMilli(1734900000123L), 42L, packed);
        System.out.println("SIGNED_MESSAGE_BODY_PACKED=" +
            encode(SignedMessageBody.Packed.STREAM_CODEC, body));

        System.out.println("DELETE_CHAT_ID7=" + encode(ClientboundDeleteChatPacket.STREAM_CODEC,
            new ClientboundDeleteChatPacket(new MessageSignature.Packed(7))));
        System.out.println("DELETE_CHAT_FULL=" + encode(ClientboundDeleteChatPacket.STREAM_CODEC,
            new ClientboundDeleteChatPacket(new MessageSignature.Packed(new MessageSignature(sigBytes)))));

        // Canonical signed payload vectors (lower-level Java helpers).
        byte[] content = "hello signed".getBytes(StandardCharsets.UTF_8);
        java.nio.ByteBuffer bb = java.nio.ByteBuffer.allocate(2048).order(java.nio.ByteOrder.BIG_ENDIAN);
        bb.putInt(1);
        bb.putLong(sender.getMostSignificantBits()).putLong(sender.getLeastSignificantBits());
        bb.putLong(session.getMostSignificantBits()).putLong(session.getLeastSignificantBits());
        bb.putInt(0);
        bb.putLong(42L);
        bb.putLong(Instant.ofEpochMilli(1734900000123L).getEpochSecond());
        bb.putInt(content.length).put(content);
        bb.putInt(1).put(sigBytes);
        byte[] payload = new byte[bb.position()];
        bb.flip();
        bb.get(payload);
        System.out.println("SIGNED_MESSAGE_PAYLOAD=" + HEX.formatHex(payload));

        java.nio.ByteBuffer pk = java.nio.ByteBuffer.allocate(24 + keyDer.length).order(java.nio.ByteOrder.BIG_ENDIAN);
        pk.putLong(sender.getMostSignificantBits()).putLong(sender.getLeastSignificantBits());
        pk.putLong(1734900000123L).put(keyDer);
        byte[] pkBytes = new byte[pk.position()];
        pk.flip();
        pk.get(pkBytes);
        System.out.println("PROFILE_KEY_PAYLOAD=" + HEX.formatHex(pkBytes));
    }
}
