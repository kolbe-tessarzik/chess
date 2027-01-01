set -e # stop at the first error, so a failed build is never reported as done
echo "Compiling engine . . ."
clang -dynamiclib -O3 -o engine.dylib engine.c -arch arm64
echo "Compiling bot . . ."
clang -dynamiclib -O3 -o  bot.dylib bot.c -arch arm64 "$@" # pass -DNNUE to score positions with the network
echo "Done"
