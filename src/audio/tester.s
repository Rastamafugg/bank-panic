        include "dp.inc"
        setdp 0
OVERRIDE equ $47
COMMAND equ $48
CHOICE equ $49
HELD equ $4a
STATUS equ $4b
        org $2000
        lda #$7c
        sta GIME_INIT0
        lda #3
        sta $ff98
        clr $ff99
        clr $ff9a
        clr $ff9c
        clr $ff9d
        clr $ff9e
        clr $ff9f
        clr $ffb0
        lda #$3f
        sta $ffb1
        sta $ffbf
        ldx #$8000
        lda #32
fill
        sta ,x+
        cmpx #$8300
        blo fill
        ldx #screen
        ldy #$8040
draw
        lda ,x+
        sta ,y+
        cmpx #screen_end
        blo draw
; Configure DDR without changing cartridge mux selection.
        lda #$30
        sta PIA_CRA
        clr $ff00
        lda #$34
        sta PIA_CRA
        lda #$38
        sta PIA_CRB
        ldb #$ff
        stb $ff02
        lda #$3c
        sta PIA_CRB
        stb $ff02
; Unknown hardware pitch/control sentinel. Boot already muted attenuators.
        ldx #OUTPUT
        ldy #initial
shadow
        lda ,y+
        sta ,x+
        cmpx #OUTPUT+11
        blo shadow
        stb OUTPUT
        stb OUTPUT+1
        stb OUTPUT+3
        stb OUTPUT+4
        stb OUTPUT+6
        stb OUTPUT+7
        stb OUTPUT+9
        stb STATUS
        lda #8
        sta GIME_IRQ
        lda GIME_IRQ
        lda #$a5
        sta RUNTIME_READY
ready
        lda GIME_IRQ
        bita #8
        beq ready
service
        ldd VBLANK_COUNT
        addd #1
        std VBLANK_COUNT
        tst OVERRIDE
        bne mailbox
        lbsr keyboard
mailbox
        lda COMMAND
        beq step
        clr COMMAND
        cmpa #$ff
        beq stop
        cmpa #$80
        blo trigger
        suba #$80
        cmpa #5
        bhs step
        lsla
        lsla
        ldu #presets
        leau a,u
        ldx #TRACKS
layers
        lda ,u+
        pshs u
        lbsr start_track
        puls u
        leax 16,x
        cmpx #OUTPUT
        blo layers
        bra step
stop
        ldx #TRACKS
silence
        lbsr release
        leax 16,x
        cmpx #OUTPUT
        blo silence
        bra step
; $01..17 music/solo, $21..37 effect, $41..57 alarm, $61..77 top.
trigger
        tfr a,b
        andb #$60
        lsrb
        ldx #TRACKS
        leax b,x
        anda #31
        deca
        lbsr start_track
step
        lbsr audio_step
        lbsr refresh
done
        nop
        lbra ready
presets fcb 0,5,255,255,0,16,255,255,0,21,255,255
        fcb 0,12,14,19,0,13,255,255
; A,D,S,P,1..5. One action per press.
keys    fcb $fd,1,1,$ef,1,2,$f7,4,3,$fe,4,4
        fcb $fd,16,$80,$fb,16,$81,$f7,16,$82,$ef,16,$83,$df,16,$84
keyboard
        ldx #keys
scan
        lda ,x
        sta $ff02
        lda $ff00
        anda 1,x
        beq press
        leax 3,x
        cmpx #keyboard
        blo scan
        clr HELD
        bra idle
press
        tst HELD
        bne idle
        inc HELD
        lda 2,x
        cmpa #4
        bhi send
        beq play
        cmpa #3
        beq mute
        cmpa #2
        beq forward
        dec CHOICE
        bpl idle
        lda #22
        sta CHOICE
        bra idle
forward
        inc CHOICE
        lda CHOICE
        cmpa #23
        blo idle
        clr CHOICE
        bra idle
mute
        lda #255
        bra send
play
        lda CHOICE
        inca
        pshs a
        ldx #TRACKS+16
clear_layers
        lbsr release
        leax 16,x
        cmpx #OUTPUT
        blo clear_layers
        puls a
send
        sta COMMAND
idle
        lda #255
        sta $ff02
        rts
refresh
        clrb
        ldx #TRACKS
active
        lslb
        tst ,x
        beq inactive
        incb
inactive
        leax 16,x
        cmpx #OUTPUT
        blo active
        lda CHOICE
        cmpd STATUS
        beq clean
        std STATUS
        ldx #hex
        lda b,x
        sta $8100+25
        lda CHOICE
        anda #15
        lda a,x
        sta $8100+10
        lda CHOICE
        lsra
        lsra
        lsra
        lsra
        lda a,x
        sta $8100+9
clean
        rts
hex     fcc "0123456789ABCDEF"
screen  fcc "    BANK PANIC   /   GMC PSG    "
        fcc "    ------------------------    "
        fcc "                                "
        fcc "    A/D  BROWSE  00-16          "
        fcc "    P    PLAY      S    STOP    "
        fcc "                                "
        fcc "    CUE  00     TRACKS   0      "
        fcc "                                "
        fcc "    MUSIC + EFFECT PRESETS      "
        fcc "    ------------------------    "
        fcc "    1    GUNSHOT                "
        fcc "    2    ROBBER HIT             "
        fcc "    3    DEPOSIT                "
        fcc "    4    BOMB / THREE LAYERS    "
        fcc "    5    FUSE TICK              "
        fcc "                                "
        fcc "    TRACK BITS   8 4 2 1        "
        fcc "    PRIORITY     LOW TO HIGH    "
screen_end
        include "mixer.s"
