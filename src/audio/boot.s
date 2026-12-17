        include "dp.inc"
        setdp 0
        org $c000
        fcc "DK"
        orcc #$50
        clr GIME_INIT1
        lda #LOW_PAGE
        sta GIME_PAR
        lda #$6c
        sta GIME_INIT0
        sta SAM_CART
        sta SAM_FAST
        clr GIME_IRQ
        clr GIME_FIRQ
        lds #STACK_TOP
        clra
        tfr a,dp
        ldx #0
clear
        clr ,x+
        cmpx #256
        blo clear
        lbsr boot_audio_init
        leax loader,pcr
        ldy #LOADER_RAM
relocate
        lda ,x+
        sta ,y+
        cmpy #LOADER_RAM+loader_end-loader
        blo relocate
        jmp LOADER_RAM
        include "audio_init.s"
loader
        leax signatures,pcr
        ldy #BOOT_SIG0
probe
        lda BOOT_BANK_INDEX
        sta SELECT
        ldd $dffe
        std ,y++
        cmpd ,x++
        bne bad
        inc BOOT_BANK_INDEX
        lda BOOT_BANK_INDEX
        cmpa #4
        blo probe
        ldd #$2021
        std GIME_PAR+1
        ldd #$2200
        std GIME_PAR+3
        leay streams,pcr
expand
        lda ,y+
        sta SELECT
        ldx ,y++
        ldu ,y++
        pshs y
        lbsr zx0_decompress
        puls y
        cmpx ,y++
        bne failure
        cmpu ,y++
        bne failure
        inc BOOT_STREAMS
        lda BOOT_STREAMS
        cmpa #22
        blo expand
        clr GMC_BANK
        sta SAM_ALLRAM
        lda #$a5
        sta BOOT_FLAG
        jmp $2000
bad
        lda BOOT_BANK_INDEX
        ora #$10
        bra error
failure
        lda #$20
error
        sta BOOT_ERROR
halt
        bra halt
        include "zx0.s"
signatures fcc "P0P1P2P3"
streams
        include "streams.inc"
loader_end
