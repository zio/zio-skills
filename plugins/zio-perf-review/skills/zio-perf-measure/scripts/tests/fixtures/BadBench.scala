package fixture

import org.openjdk.jmh.annotations._

@State(Scope.Thread)
@Fork(1)
@Warmup(iterations = 0)
class BadBench {
  @Param(Array("10"))
  var unused: Int = _

  @Setup(Level.Invocation)
  def setup(): Unit = ()

  @Benchmark
  def pure(): Unit = { val x = 1 + 1 }
}
